"""Local default-model selector and fixed reasoning effort regression tests.
All upstream calls are mocked; no API credit is consumed.
"""
import json
from unittest.mock import patch

from fastapi.testclient import TestClient

from demo_server.app import app
from demo_server.providers import default_model_choices, default_provider
from demo_server.responses_adapter import FIXED_REASONING_EFFORT, MAX_RESPONSE_TOKENS, post_responses


MODELS = 'gpt-6.1-terra,gpt-6.1-sol,gpt-6-astra'


def configure(monkeypatch):
    monkeypatch.setenv('EHS_VISION_BASE_URL', 'https://newapi.example/v1')
    monkeypatch.setenv('EHS_VISION_MODEL', 'gpt-6.1-terra')
    monkeypatch.setenv('EHS_VISION_API_TYPE', 'responses')
    monkeypatch.setenv('EHS_VISION_API_KEY', 'SERVER-SECRET-KEY-FOR-TEST')
    monkeypatch.setenv('EHS_ALLOW_REMOTE', '1')
    monkeypatch.setenv('EHS_DEFAULT_MODELS', MODELS)
    monkeypatch.delenv('EHS_DEMO_ACCESS_CODE', raising=False)


def test_default_model_catalog_and_provider(monkeypatch):
    configure(monkeypatch)
    assert default_model_choices() == MODELS.split(',')
    assert default_provider('gpt-6.1-sol')['model'] == 'gpt-6.1-sol'
    assert default_provider('gpt-6-astra')['reasoning_effort'] == 'max'
    status = TestClient(app).get('/api/status')
    assert status.status_code == 200
    assert status.json()['default_models'] == MODELS.split(',')
    assert 'SERVER-SECRET-KEY-FOR-TEST' not in status.text


def test_frontend_sends_only_allowlisted_default_model(monkeypatch):
    configure(monkeypatch)
    chosen = []

    def fake_stream(photo, provider):
        chosen.append(provider['model'])
        yield {'event': 'result', 'data': {'model': provider['model'], 'status': 'CANDIDATES_READY'}}

    monkeypatch.setattr('demo_server.app.run_demo', fake_stream)
    c = TestClient(app)
    for model in MODELS.split(','):
        r = c.post('/api/analyze', data={'sample_id': 'scene-01',
                                         'provider_mode': 'default',
                                         'default_model': model,
                                         'remote_consent': 'true'})
        assert r.status_code == 200
        assert model in r.text
    assert chosen == MODELS.split(',')
    for model in ('gpt-6.1-unknown', 'gpt-5.4', 'gpt-6-astra\nInjected:true'):
        r = c.post('/api/analyze', data={'sample_id': 'scene-01',
                                         'provider_mode': 'default',
                                         'default_model': model,
                                         'remote_consent': 'true'})
        assert r.status_code == 400
    assert chosen == MODELS.split(',')


def test_backend_reasoning_max_and_adequate_budget():
    class FakeResponse:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {'status': 'completed', 'output_text': '{"ok":true}'}

    assert FIXED_REASONING_EFFORT == 'max'
    with patch('demo_server.responses_adapter.requests.post', return_value=FakeResponse()) as post:
        p = {'model': 'gpt-6.1-terra', 'endpoint': 'https://example.com/v1/responses',
             'key': 'SECRET-TEST-ONLY', 'reasoning_effort': 'low'}
        result = post_responses(p, 'system', [
            {'type': 'text', 'text': 'check'},
            {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,YQ=='}}])
    assert result == {'ok': True}
    payload = post.call_args.kwargs['json']
    assert payload['reasoning'] == {'effort': 'max'}
    assert payload['max_output_tokens'] == MAX_RESPONSE_TOKENS >= 25000
    assert post.call_args.kwargs['allow_redirects'] is False
    assert 'SECRET-TEST-ONLY' not in json.dumps(payload)
