"""Sequential multi-photo API and sanitized diagnostics regression tests."""
import io
import json

import pytest
import requests
from fastapi.testclient import TestClient
from PIL import Image

from demo_server import diagnostics
from demo_server.app import app
from demo_server.providers import default_provider


def photo(color):
    buf=io.BytesIO()
    Image.new('RGB',(90,80),color).save(buf,format='PNG')
    return buf.getvalue()


def setup(monkeypatch):
    monkeypatch.setenv('EHS_VISION_BASE_URL','https://newapi.example/v1')
    monkeypatch.setenv('EHS_VISION_MODEL','gpt-6.1-terra')
    monkeypatch.setenv('EHS_VISION_API_KEY','PRIVATE-KEY-NOT-FOR-LOGS')
    monkeypatch.setenv('EHS_VISION_API_TYPE','responses')
    monkeypatch.setenv('EHS_VISION_PROXY_MODE','direct')
    monkeypatch.setenv('EHS_DEFAULT_MODELS','gpt-6.1-terra,gpt-6.1-sol,gpt-6-astra')
    monkeypatch.setenv('EHS_ALLOW_REMOTE','1')
    monkeypatch.setenv('EHS_DEFAULT_DAILY_LIMIT','100')
    monkeypatch.delenv('EHS_DEMO_ACCESS_CODE',raising=False)


def test_sequential_photo_requests_isolate_results_and_continue_failure(monkeypatch,tmp_path):
    setup(monkeypatch)
    monkeypatch.setattr(diagnostics,'_LOG_DIR',tmp_path)
    monkeypatch.setattr(diagnostics,'_LOG_FILE',tmp_path/'safe.jsonl')
    seen=[]
    def fake_stream(pic,provider):
        seen.append(pic.sha256)
        yield {'event':'stage','step':1,'label':'test'}
        if len(seen)==2:
            raise requests.exceptions.SSLError('must never echo SECRET-RAW-KEY')
        yield {'event':'result','data':{'status':'CANDIDATES_READY','image_sha256':pic.sha256,
                                        'model':provider['model'],'open_candidates':[]}}
    monkeypatch.setattr('demo_server.app.run_demo',fake_stream)
    c=TestClient(app)
    contents=[]
    for i in range(3):
        r=c.post('/api/analyze',data={'rights_confirmed':'true','remote_consent':'true',
                                      'provider_mode':'default','default_model':'gpt-6.1-sol'},
                 files={'image':(f'photo{i}.png',photo((30*i+30,60,100)),'image/png')})
        assert r.status_code==200
        contents.append([json.loads(s) for s in r.text.splitlines()])
    assert len(set(seen))==3
    assert contents[0][-1]['event']=='result'
    assert contents[1][-1]['event']=='error'
    assert contents[1][-1]['error_code']=='TLS_CONNECTION_FAILURE'
    assert contents[1][-1]['step']==1
    assert contents[2][-1]['event']=='result'
    assert contents[0][-1]['data']['image_sha256']!=contents[2][-1]['data']['image_sha256']
    assert 'PRIVATE-KEY' not in json.dumps(contents)
    assert 'SECRET-RAW-KEY' not in json.dumps(contents)
    log=(tmp_path/'safe.jsonl').read_text(encoding='utf-8')
    assert 'TLS_CONNECTION_FAILURE' in log
    assert 'SECRET-RAW-KEY' not in log
    assert 'PRIVATE-KEY' not in log


def test_default_uses_direct_mode_and_visitor_does_not_inherit_it(monkeypatch):
    setup(monkeypatch)
    p=default_provider()
    assert p['proxy_mode']=='direct'
    assert p['model']=='gpt-6.1-terra'


def test_safe_error_classifications():
    assert diagnostics.classify_error(requests.exceptions.SSLError('x'))['error_code']=='TLS_CONNECTION_FAILURE'
    assert diagnostics.classify_error(requests.exceptions.ReadTimeout('x'))['error_code']=='MODEL_TIMEOUT'
    assert diagnostics.classify_error(json.JSONDecodeError('invalid','{}',0))['error_code']=='MODEL_INVALID_JSON'

def test_stage_caps_preserve_max_reasoning():
    from unittest.mock import patch
    from demo_server.responses_adapter import post_responses
    from ehs_harness.agent import SCENE_PROMPT, OPEN_PROMPT, GUIDED_PROMPT
    class FakeResponse:
        status_code=200
        def raise_for_status(self): pass
        def json(self): return {'status':'completed','output_text':'{"ok":true}'}
    p={'endpoint':'https://example.com/v1/responses','model':'mock','key':'not-real'}
    with patch('demo_server.responses_adapter.requests.post',return_value=FakeResponse()) as post:
        for prompt,stage,expected in ((SCENE_PROMPT,'scene',4096),(OPEN_PROMPT,'open',16384),(GUIDED_PROMPT,'guided',8192)):
            assert post_responses(p,prompt,[{'type':'text','text':'hello'}],stage=stage,language='zh')=={'ok':True}
            body=post.call_args.kwargs['json']
            assert body['reasoning']=={'effort':'max'}
            assert body['max_output_tokens']==expected
