import json
from unittest.mock import patch
from demo_server.responses_adapter import post_responses, _responses_text
from demo_server.providers import default_provider


def test_responses_extract_message():
    data = {'status': 'completed', 'output': [
        {'type': 'reasoning', 'content': []},
        {'type': 'message', 'content': [{'type': 'output_text', 'text': '{"ok":true}'}]}
    ]}
    assert _responses_text(data) == '{"ok":true}'


def test_responses_convert_content_without_leaking_key():
    provider = {
        'api_type': 'responses',
        'endpoint': 'https://example.com/v1/responses',
        'model': 'vision-mock', 'key': 'dummy-private-key'
    }
    class FakeResponse:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {'status': 'completed', 'output_text': '{"result":"ok"}'}
    with patch('demo_server.responses_adapter.requests.post', return_value=FakeResponse()) as req:
        result = post_responses(provider, 'Test system', [
            {'type':'text','text':'foo'},
            {'type':'image_url','image_url':{'url':'data:image/jpeg;base64,YQ=='}}
        ])
    assert result == {'result':'ok'}
    kwargs = req.call_args.kwargs
    assert kwargs['json']['input'][0]['content'][1]['type'] == 'input_image'
    assert kwargs['json']['input'][0]['content'][0]['type'] == 'input_text'
    assert kwargs['json']['model'] == 'vision-mock'
    assert kwargs['allow_redirects'] is False
    assert 'dummy-private-key' not in json.dumps(kwargs['json'])


def test_default_provider_uses_responses(monkeypatch):
    monkeypatch.setenv('EHS_VISION_BASE_URL', 'https://example.com/v1')
    monkeypatch.setenv('EHS_VISION_MODEL', 'vision-mock')
    monkeypatch.setenv('EHS_VISION_API_KEY', 'dummy-key')
    monkeypatch.setenv('EHS_ALLOW_REMOTE', '1')
    monkeypatch.setenv('EHS_VISION_API_TYPE', 'responses')
    got = default_provider()
    assert got['endpoint'] == 'https://example.com/v1/responses'
    assert got['api_type'] == 'responses'
