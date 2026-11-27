import io
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from demo_server import inference
from demo_server.app import app


@pytest.fixture

def client(monkeypatch):
    monkeypatch.delenv('EHS_DEMO_ACCESS_CODE', raising=False)
    return TestClient(app)


def make_image(format='PNG'):
    b=io.BytesIO()
    Image.new('RGB',(160,110),(130,145,156)).save(b,format=format)
    return b.getvalue()


def test_samples_status_and_csp(client, monkeypatch):
    monkeypatch.setattr('demo_server.app.default_status', lambda: {'ready': False, 'remote': False, 'model':'fake', 'message':'not connected'})
    r=client.get('/')
    assert r.status_code==200 and 'EHS Inspector' in r.text
    assert 'Content-Security-Policy' in r.headers
    r=client.get('/api/status')
    assert r.status_code==200 and len(r.json()['samples'])==3
    assert r.json()['legal_rag'] in {'CANDIDATE_RETRIEVAL_AVAILABLE', 'SOURCE_TITLES_ONLY', 'UNAVAILABLE'}
    assert r.json()['legal_applicability_review']=='HUMAN_REVIEW_REQUIRED'
    assert client.get('/samples/scene-01').headers['content-type']=='image/jpeg'
    assert client.get('/samples/../../etc/passwd').status_code in (400, 404)
    assert client.get('/assets/app.js').status_code==200


def test_image_sanitization_and_invalid_input():
    pic=inference.prepare_photo(make_image())
    assert pic.width==160 and pic.height==110
    assert pic.original_sha256!=pic.sha256
    with Image.open(io.BytesIO(pic.jpeg_bytes)) as im:
        assert im.format=='JPEG' and not im.getexif()
    with pytest.raises(inference.DemoInputError): inference.prepare_photo(b'<svg><script>bad</script></svg>')
    with pytest.raises(inference.DemoInputError): inference.prepare_photo(b'X'*(8*1024*1024+1))
    with pytest.raises(inference.DemoInputError): inference.prepare_photo(b'')


def test_upload_requires_permission(client):
    blob=make_image()
    r=client.post('/api/analyze', files={'image':('photo.png',blob,'image/png')})
    assert r.status_code==400
    assert '确认' in r.json()['detail']
    r=client.post('/api/analyze', data={'sample_id':'missing'})
    assert r.status_code==400
    r=client.post('/api/analyze', data={'sample_id':'scene-01'}, headers={'Origin':'https://other.example'})
    assert r.status_code==403


def test_remote_requires_operator_opt_in_and_visitor_consent(client, monkeypatch):
    monkeypatch.setenv('EHS_VISION_BASE_URL','https://model.example/v1')
    monkeypatch.setenv('EHS_VISION_MODEL','sample-vlm')
    monkeypatch.setenv('EHS_VISION_API_KEY','secret')
    monkeypatch.delenv('EHS_ALLOW_REMOTE',raising=False)
    r=client.post('/api/analyze',data={'sample_id':'scene-01','remote_consent':'true'})
    assert r.status_code==503 and '默认视觉 API' in r.json()['detail']
    monkeypatch.setenv('EHS_ALLOW_REMOTE','1')
    r=client.post('/api/analyze',data={'sample_id':'scene-01'})
    assert r.status_code==400 and '远程模型' in r.json()['detail']


def test_access_code_gate(client, monkeypatch):
    monkeypatch.setenv('EHS_DEMO_ACCESS_CODE','testpass')
    assert client.get('/api/status').status_code==401
    assert client.get('/api/status',headers={'X-Access-Code':'wrong'}).status_code==401
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr('demo_server.app.default_status',lambda: {'ready': False})
        assert client.get('/api/status',headers={'X-Access-Code':'testpass'}).status_code==200


def test_dual_channel_mock_not_real_model(monkeypatch):
    captured=[]
    def fake_post(provider,prompt,content,timeout=180):
        captured.append((prompt,content))
        if len(captured)==1:
            return {'scene_tags':['egress'], 'visible_objects':['door','metal crossbar']}
        if len(captured)==2:
            return {'observations':[]}  # intentionally missed obstacle
        checks=next(json.loads(x['text'])['questions'] for x in content if x.get('type')=='text' and 'questions' in x['text'])
        out=[]
        for q in checks:
            is_obstacle=q['check_id']=='G01'
            out.append({'check_id':q['check_id'],'photo_ids':[inference.PHOTO_ID] if is_obstacle else [],
                        'status':'abnormal_visible' if is_obstacle else 'not_in_frame',
                        'visible_fact':'横杆横跨门洞的一部分' if is_obstacle else '画面不覆盖此项',
                        'risk_candidate':'可能影响人员通行，但也可能是设计的应急机构' if is_obstacle else '',
                        'uncertainty':'无法由静态图确定工作机理',
                        'on_site_checks':['核对结构功能与紧急开启试验'] if is_obstacle else []})
        return {'results':out}
    monkeypatch.setattr(inference,'_post_json',fake_post)
    p=inference.prepare_photo(make_image())
    events=list(inference.run_demo(p,provider={'model':'fake-vlm','remote':False,'key':'', 'endpoint':'http://localhost'}))
    result=events[-1]['data']
    assert result['open_candidates']==[]
    assert any(r['check_id']=='G01' and r['status']=='abnormal_visible' for r in result['guided_results'])
    assert result['law_verification']=='NOT_RUN'
    assert result['human_review_required'] is True
    assert result['status']=='CANDIDATES_READY'
    assert len(captured)>=3
    assert '应急' not in captured[1][0] or 'emergency' in captured[1][0].lower()
    # Historical source answers were not supplied to any prompt.
    assert not any('生产一车间的安全出口疏散通道受阻' in str(c) for c in captured)


def test_incomplete_check_is_not_mislabeled_clear(monkeypatch):
    calls=[0]
    def fake_post(provider,prompt,content,timeout=180):
        calls[0]+=1
        if calls[0]==1:return {'scene_tags':['general'],'visible_objects':[]}
        if calls[0]==2:return {'observations':[]}
        return {'results':[]}  # invalid, must be treated as failure
    monkeypatch.setattr(inference,'_post_json',fake_post)
    events=list(inference.run_demo(inference.prepare_photo(make_image()),provider={'model':'fake-vlm','remote':False}))
    result=events[-1]['data']
    assert result['status']=='PARTIAL_REVIEW_NEEDED'
    assert result['failed_check_ids']
    assert result['guided_results']==[]


def test_streaming_endpoint_with_fake_model(client,monkeypatch):
    monkeypatch.setenv('EHS_VISION_BASE_URL','http://127.0.0.1:11434/v1')
    monkeypatch.setenv('EHS_VISION_MODEL','fake')
    def fake_stream(photo,provider):
        yield {'event':'stage','step':1,'label':'识别'}
        yield {'event':'result','data':{'status':'CANDIDATES_READY','legal_status':'NOT_VERIFIED'}}
    monkeypatch.setattr('demo_server.app.run_demo',fake_stream)
    r=client.post('/api/analyze',data={'sample_id':'scene-01'})
    assert r.status_code==200 and r.headers['content-type'].startswith('application/x-ndjson')
    lines=[json.loads(x) for x in r.text.splitlines()]
    assert [x['event'] for x in lines]==['stage','result']
    r=client.post('/api/analyze',data={'rights_confirmed':'true'},
                  files={'image':('x.png',make_image(),'image/png')})
    assert r.status_code==200
