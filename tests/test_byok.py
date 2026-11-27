"""Security and API-first tests. Mock API responses do not imply a live vision model."""
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from demo_server import providers
from demo_server.app import app, BUDGET
from demo_server import inference


def image():
    buffer = io.BytesIO()
    Image.new('RGB', (100, 100), (122, 144, 133)).save(buffer, format='PNG')
    return buffer.getvalue()


def test_default_has_no_embedded_model(monkeypatch):
    for k in ('EHS_VISION_BASE_URL','EHS_VISION_MODEL','EHS_VISION_API_KEY','EHS_ALLOW_REMOTE'):
        monkeypatch.delenv(k, raising=False)
    status = providers.default_status()
    assert not status['ready']
    assert status['verification'] == 'NOT_TESTED'
    assert '2b' not in str(status).lower() and 'ollama' not in str(status).lower()
    with pytest.raises(ValueError):
        providers.default_provider()
    response = TestClient(app).post('/api/analyze', data={'sample_id':'scene-01', 'remote_consent':'true'})
    assert response.status_code == 503


def test_visitor_catalog_no_arbitrary_url(monkeypatch):
    monkeypatch.delenv('EHS_BYOK_EXTRA_PROVIDERS_JSON', raising=False)
    all_ = providers.public_visitor_catalog()
    assert 'base_url' not in all_[0]
    assert 'bailian-cn' in [p['id'] for p in all_]
    assert providers.visitor_provider('bailian-cn', 'qwen3-vl-plus', 'abc-123456')['endpoint'].endswith('/chat/completions')
    for evil in ['http://169.254.169.254/latest', 'https://127.0.0.1/v1',
                 'https://localhost/v1', 'https://user@bad.example/v1']:
        with pytest.raises(ValueError):
            providers._safe_base_url(evil)
    with pytest.raises(ValueError):
        providers.visitor_provider('http://169.254.169.254', 'qwen3-vl-plus', 'abcdef12345')
    with pytest.raises(ValueError):
        providers.visitor_provider('bailian-cn', 'model\nInjected: yes', 'abcdef12345')
    with pytest.raises(ValueError):
        providers.visitor_provider('bailian-cn', 'qwen3-vl-plus', 'xx')


def test_operator_only_extra_provider(monkeypatch):
    monkeypatch.setenv('EHS_BYOK_EXTRA_PROVIDERS_JSON', json.dumps([
        {'id':'cloudpartner', 'label':'自建 GPU 服务', 'base_url':'https://gpu.example.com/v1', 'hint':'Model ID'}
    ]))
    p=providers.visitor_provider('cloudpartner','special-vision','visitor-key-12345')
    assert p['provider_label']=='自建 GPU 服务'
    assert p['endpoint']=='https://gpu.example.com/v1/chat/completions'
    monkeypatch.setenv('EHS_BYOK_EXTRA_PROVIDERS_JSON', json.dumps([
        {'id':'internal','label':'Bad', 'base_url':'http://10.0.0.1/v1'}
    ]))
    with pytest.raises(ValueError):
        providers.visitor_catalog()


def test_byok_requires_consent_and_does_not_echo_secret(monkeypatch):
    monkeypatch.delenv('EHS_DEMO_ACCESS_CODE', raising=False)
    monkeypatch.delenv('EHS_BYOK_EXTRA_PROVIDERS_JSON', raising=False)
    secret='VISITOR-API-KEY-TEST-123'
    data={'sample_id':'scene-01', 'provider_mode':'visitor',
          'visitor_provider_id':'bailian-cn','visitor_model':'qwen3-vl-plus',
          'visitor_api_key':secret}
    client=TestClient(app)
    r=client.post('/api/analyze',data=data)
    assert r.status_code==400 and secret not in r.text
    assert '远程模型服务' in r.text
    captures=[]
    def fake_stream(photo, provider):
        captures.append(provider)
        yield {'event':'stage','step':1,'label':'模型识别'}
        yield {'event':'result','data':{'model':provider['model'],'provider_mode':'visitor',
                                      'model_provider':provider['provider_label']}}
    monkeypatch.setattr('demo_server.app.run_demo',fake_stream)
    r=client.post('/api/analyze',data={**data, 'remote_consent':'true'})
    assert r.status_code==200
    assert captures[0]['key']==secret
    assert secret not in r.text
    assert 'qwen3-vl-plus' in r.text
    status=client.get('/api/status').json()
    assert secret not in json.dumps(status)
    assert status['vision']['verification']=='NOT_TESTED'


def test_default_uses_operator_key_and_no_key_leaks(monkeypatch):
    monkeypatch.setenv('EHS_VISION_BASE_URL','https://dashscope.aliyuncs.com/compatible-mode/v1')
    monkeypatch.setenv('EHS_VISION_MODEL','qwen3-vl-plus')
    monkeypatch.setenv('EHS_VISION_API_KEY','SERVER-KEY-DO-NOT-LEAK')
    monkeypatch.setenv('EHS_ALLOW_REMOTE','1')
    monkeypatch.delenv('EHS_DEMO_ACCESS_CODE',raising=False)
    cfg=providers.default_provider()
    assert cfg['key']=='SERVER-KEY-DO-NOT-LEAK'
    r=TestClient(app).get('/api/status')
    assert r.json()['vision']['ready']
    assert 'SERVER-KEY' not in r.text
    assert 'API 已配置' in r.json()['vision']['message']


def test_no_open_redirect_for_api_key(monkeypatch):
    class FakeResponse:
        status_code=302
        text='go elsewhere'
    captures=[]
    def fake_post(endpoint, **kwargs):
        captures.append(kwargs)
        return FakeResponse()
    monkeypatch.setattr(inference.requests,'post',fake_post)
    with pytest.raises(ValueError, match='重定向'):
        inference._post_json({'model':'vision', 'endpoint':'https://api.example.com/v1/chat/completions','key':'secret'},
                             'system',[{'type':'text','text':'test'}])
    assert captures[0]['allow_redirects'] is False
