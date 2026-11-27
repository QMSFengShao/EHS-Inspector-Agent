"""End-to-end HTTP protocol test against an explicit mock endpoint, NOT a real visual model."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from demo_server import inference


def test_mock_compatible_http_provider(monkeypatch):
    calls=[]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self):
            if self.path != '/v1/models':
                self.send_error(404);return
            raw=json.dumps({'data':[{'id':'mock-model'}]}).encode()
            self.send_response(200);self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        def do_POST(self):
            if self.path!='/v1/chat/completions':
                self.send_error(404);return
            body=self.rfile.read(int(self.headers['Content-Length']))
            data=json.loads(body)
            calls.append(data)
            assert data['model']=='mock-model'
            assert data['response_format']=={'type':'json_object'}
            content=data['messages'][1]['content']
            assert any(x.get('type')=='image_url' and x['image_url']['url'].startswith('data:image/jpeg;base64,') for x in content)
            if len(calls)==1:
                result={'scene_tags':['egress'],'visible_objects':['door','crossbar']}
            elif len(calls)==2:
                result={'observations':[{'photo_id':inference.PHOTO_ID,
                         'visible_fact':'门洞前有横杆','risk_candidate':'需要核对其设计用途',
                         'uncertainty':'无法确定应急开启动作','on_site_checks':['查阅设计说明并试验']} ]}
            else:
                questions=next(json.loads(x['text'])['questions'] for x in content if x.get('type')=='text' and 'questions' in x['text'])
                result={'results':[{'check_id':q['check_id'],'photo_ids':[], 'status':'insufficient_evidence',
                                    'visible_fact':'无法确认', 'risk_candidate':'',
                                    'uncertainty':'需要现场核对','on_site_checks':['核实工作机理']} for q in questions]}
            raw=json.dumps({'choices':[{'message':{'content':json.dumps(result,ensure_ascii=False)}}]}).encode()
            self.send_response(200);self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)

    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    port=server.server_address[1]
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        monkeypatch.setenv('EHS_VISION_BASE_URL',f'http://127.0.0.1:{port}/v1')
        monkeypatch.setenv('EHS_VISION_MODEL','mock-model')
        assert inference.provider_status()['ready'] is True
        sample=(inference.__file__.replace('inference.py','samples/scene-01.jpg'))
        with open(sample,'rb') as f:
            photo=inference.prepare_photo(f.read())
        events=list(inference.run_demo(photo))
        result=events[-1]['data']
        assert result['model']=='mock-model'
        assert result['status']=='CANDIDATES_READY'
        assert len(result['open_candidates'])==1
        assert len(result['guided_results'])==len(result['checks'])
        assert all(x['status']=='insufficient_evidence' for x in result['guided_results'])
        assert len(calls)>=3
        assert result['law_verification']=='NOT_RUN'
    finally:
        server.shutdown();server.server_close();thread.join(timeout=2)
