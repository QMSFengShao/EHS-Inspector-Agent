"""Explicit opt-in checkpoint reuse. All model calls are mocked."""
import io
import json

import pytest
import requests
from fastapi.testclient import TestClient
from PIL import Image

from demo_server import inference, stage_reuse
from demo_server.app import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv('EHS_DEMO_ACCESS_CODE', raising=False)
    monkeypatch.setenv('EHS_VISION_BASE_URL', 'http://127.0.0.1:11434/v1')
    monkeypatch.setenv('EHS_VISION_MODEL', 'mock-vision')
    monkeypatch.setenv('EHS_DEFAULT_MODELS', 'mock-vision,other-model')
    monkeypatch.setenv('EHS_VISION_API_TYPE', 'chat')
    monkeypatch.setenv('EHS_VISION_API_KEY', '')
    monkeypatch.setenv('EHS_DEFAULT_DAILY_LIMIT', '1000')
    monkeypatch.setattr('demo_server.app._take_budget', lambda mode: True)
    stage_reuse._CACHE.clear()
    yield TestClient(app)
    stage_reuse._CACHE.clear()


def picture(color=(10, 20, 30)):
    fp = io.BytesIO()
    Image.new('RGB', (128, 96), color).save(fp, format='PNG')
    return fp.getvalue()


def analyze(client, image, **form):
    return client.post('/api/analyze',
                       data={'rights_confirmed': 'true', 'remote_consent': 'true', **form},
                       files={'image': ('sample.png', image, 'image/png')})


def events(response):
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


def mock_inference(monkeypatch, fail_at=None):
    calls = []
    failed = set()
    checks = [
        {'id': 'G01', 'question': '出口通行是否畅通'},
        {'id': 'M01', 'question': '机械防护是否可见'},
    ]
    monkeypatch.setattr(inference, 'retrieve_checks', lambda *a, **kw: checks)
    monkeypatch.setattr(inference, '_guided_batches', lambda rows, **kw: [[r] for r in rows])

    def fake(provider, prompt, content, *, timeout, stage, language):
        label = stage
        if stage == 'guided':
            payload = json.loads(content[0]['text'])
            label += ':' + payload['questions'][0]['check_id']
        calls.append(label)
        if label == fail_at and label not in failed:
            failed.add(label)
            raise requests.exceptions.ConnectionError('private simulated upstream disconnect')
        if stage == 'scene':
            return {'scene_tags': ['general'], 'visible_objects': ['出口', '输送机']}
        if stage == 'open':
            return {'observations': [{
                'photo_id': inference.PHOTO_ID, 'visible_fact': '出口处有横杆',
                'risk_candidate': '通行受限', 'uncertainty': '待复核',
                'on_site_checks': ['检查通道'],
            }]}
        q = payload['questions'][0]
        return {'results': [{
            'check_id': q['check_id'], 'photo_ids': [inference.PHOTO_ID],
            'status': 'insufficient_evidence', 'visible_fact': '画面有限',
            'risk_candidate': '需人工复核', 'uncertainty': '画面不足',
            'on_site_checks': ['现场核验'],
        }]}

    monkeypatch.setattr(inference, '_post_stage', fake)
    return calls


def test_open_stage_failure_resumes_without_repeating_scene(client, monkeypatch):
    calls = mock_inference(monkeypatch, fail_at='open')
    image = picture()
    first = events(analyze(client, image, reuse_successful_stages='true'))
    assert first[0]['event'] == 'stage'
    token = first[0]['resume_token']
    assert first[-1]['event'] == 'error'
    assert first[-1]['resume_token'] == token
    assert first[-1]['cached_successful_calls'] == 1
    assert calls == ['scene', 'open']

    # There is no automatic replay and unconfirmed requests are refused.
    refused = analyze(client, image, resume_token=token)
    assert refused.status_code == 400
    assert calls == ['scene', 'open']

    second = events(analyze(client, image, resume_token=token, acknowledge_retry='true'))
    assert second[-1]['event'] == 'result'
    result = second[-1]['data']
    assert result['status'] == 'CANDIDATES_READY'
    assert result['reused_stage_calls'] == 1
    assert result['cached_successful_calls'] == 4
    assert calls == ['scene', 'open', 'open', 'guided:G01', 'guided:M01']


def test_guided_failure_reuses_all_successful_stages_and_groups(client, monkeypatch):
    calls = mock_inference(monkeypatch, fail_at='guided:M01')
    image = picture()
    first = events(analyze(client, image, reuse_successful_stages='true'))
    result = first[-1]['data']
    assert result['status'] == 'PARTIAL_REVIEW_NEEDED'
    assert result['failed_check_ids'] == ['M01']
    assert result['cached_successful_calls'] == 3
    assert calls == ['scene', 'open', 'guided:G01', 'guided:M01']
    token = result['resume_token']

    second = events(analyze(client, image, resume_token=token, acknowledge_retry='true'))
    result2 = second[-1]['data']
    assert result2['status'] == 'CANDIDATES_READY'
    assert result2['failed_check_ids'] == []
    assert result2['reused_stage_calls'] == 3
    assert calls == ['scene', 'open', 'guided:G01', 'guided:M01', 'guided:M01']

    # Recover a fully completed response if the prior client lost the result.
    third = events(analyze(client, image, resume_token=token, acknowledge_retry='true'))
    assert third[-1]['data']['reused_stage_calls'] == 4
    assert len(calls) == 5


def test_token_bound_to_image_model_language_and_expiry(client, monkeypatch):
    calls = mock_inference(monkeypatch)
    image = picture()
    result = events(analyze(client, image, reuse_successful_stages='true'))[-1]['data']
    token = result['resume_token']
    for altered, form in (
        (picture((90, 100, 110)), {}),
        (image, {'response_language': 'en'}),
        (image, {'default_model': 'other-model'}),
    ):
        response = analyze(client, altered, resume_token=token, acknowledge_retry='true', **form)
        assert response.status_code == 409
    assert len(calls) == 4
    stage_reuse._CACHE[token].expires_at = 0
    response = analyze(client, image, resume_token=token, acknowledge_retry='true')
    assert response.status_code == 409
    assert len(calls) == 4


def test_legacy_client_never_creates_checkpoint(client, monkeypatch):
    calls = mock_inference(monkeypatch)
    result = events(analyze(client, picture()))[-1]['data']
    assert result['status'] == 'CANDIDATES_READY'
    assert 'resume_token' not in result
    assert not stage_reuse._CACHE
    assert len(calls) == 4


def test_checkpoint_cache_is_bounded_and_signature_checked():
    stage_reuse._CACHE.clear()
    try:
        tokens = [stage_reuse.create('scope').token for _ in range(stage_reuse.MAX_CHECKPOINTS + 1)]
        assert len(stage_reuse._CACHE) == stage_reuse.MAX_CHECKPOINTS
        assert stage_reuse.resolve(tokens[0], 'scope') is None
        cp = stage_reuse.resolve(tokens[-1], 'scope')
        assert cp is not None
        cp.remember('scene', 'a', {'x': [1]})
        assert cp.recall('scene', 'b') is None
        value = cp.recall('scene', 'a')
        assert value == {'x': [1]}
        value['x'].append(2)
        assert cp.recall('scene', 'a') == {'x': [1]}
        cp.remember('oversized', 'a', {'x': 'z' * stage_reuse.MAX_STAGE_BYTES})
        assert 'oversized' not in cp.entries
        assert stage_reuse.resolve(tokens[-1], 'different-scope') is None
    finally:
        stage_reuse._CACHE.clear()
