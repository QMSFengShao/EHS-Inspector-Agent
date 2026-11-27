import json
import tempfile
from pathlib import Path

import pytest
from docx import Document
from docx.shared import Inches
from PIL import Image

from ehs_harness.benchmark import prepare_legacy_benchmark,benchmark_summary
from ehs_harness.core import load_manifest,export_reviewed_docx


def test_three_column_answer_key_blinded_from_vision():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); img=root/'x.png';Image.new('RGB',(140,130),'white').save(img)
        d=Document();t=d.add_table(rows=3,cols=3)
        for j,x in enumerate(('序号','存在隐患描述','隐患照片')):t.cell(0,j).text=x
        t.cell(1,0).text='1';t.cell(1,1).text='违规风险描述仅用于参考，不得提交模型'
        t.cell(1,2).paragraphs[0].add_run().add_picture(str(img),width=Inches(.6))
        t.cell(2,0).text='2';t.cell(2,1).text='未提供证明材料'
        src=root/'input.docx';d.save(src)
        w=root/'work';answer=root/'labels.json'
        data=prepare_legacy_benchmark(str(src),str(w),str(answer))
        assert data['total_rows']==2 and data['rows_with_photos']==1 and data['photos']==1
        m=load_manifest(w)
        assert m['mode']=='legacy_benchmark'
        assert '违规风险描述' not in json.dumps(m,ensure_ascii=False)
        assert '违规风险描述' in answer.read_text()
        assert m['items'][0]['vision']['status']=='NOT_RUN'
        assert m['items'][1]['vision']['status']=='NO_IMAGE'
        assert data['model_accuracy'] is None
        with pytest.raises(ValueError, match='Benchmark mode cannot export'):
            export_reviewed_docx(str(w),str(root/'wrong.docx'),allow_zero_reviewed=True)
        with pytest.raises(ValueError,match='OUTSIDE'):
            prepare_legacy_benchmark(str(src),str(root/'work2'),str(root/'work2'/'answers.json'))




def test_legacy_vision_payload_contains_no_groundtruth():
    from http.server import BaseHTTPRequestHandler,HTTPServer
    from threading import Thread
    from ehs_harness.vision import analyze_vision
    received=[]
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            n=int(self.headers.get('Content-Length','0'))
            req=json.loads(self.rfile.read(n))
            received.append(req)
            out=json.dumps({'choices':[{'message':{'content':json.dumps({'observations':[{
                'photo_id':'legacy-t00-r001-e01',
                'visible_fact':'模拟白色图片', 'risk_candidate':'无可判断危险',
                'uncertainty':'仅测试传输','on_site_checks':['人工核查']
            }]},ensure_ascii=False)}}]}).encode()
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(out)))
            self.end_headers();self.wfile.write(out)
        def log_message(self,*args):pass
    http=HTTPServer(('127.0.0.1',0),H)
    thread=Thread(target=http.serve_forever,daemon=True);thread.start()
    try:
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);img=root/'x.png';Image.new('RGB',(140,130),'white').save(img)
            d=Document();t=d.add_table(rows=2,cols=3)
            for j,x in enumerate(('序号','存在隐患描述','隐患照片')):t.cell(0,j).text=x
            t.cell(1,0).text='1';t.cell(1,1).text='SECRET_FORBIDDEN_GOLD_LABEL'
            t.cell(1,2).paragraphs[0].add_run().add_picture(str(img),width=Inches(.6))
            src=root/'in.docx';d.save(src)
            w=root/'w';answers=root/'answers.json'
            prepare_legacy_benchmark(str(src),str(w),str(answers))
            result=analyze_vision(str(w),base_url=f'http://127.0.0.1:{http.server_port}/v1',model='mock')
            assert result['analyzed_items']==1
            serialized=json.dumps(received,ensure_ascii=False)
            assert 'SECRET_FORBIDDEN_GOLD_LABEL' not in serialized
            assert 'image_url' in serialized
            assert 'legacy-t00-r001-e01' in serialized
            assert load_manifest(w)['items'][0]['vision']['status']=='CANDIDATES_ONLY'
    finally:
        http.shutdown();http.server_close()
