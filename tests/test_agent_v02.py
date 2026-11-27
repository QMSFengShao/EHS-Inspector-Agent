import json
import tempfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from docx import Document
from docx.shared import Inches
from PIL import Image

from ehs_harness.agent import (run_agent, run_pipeline, agent_summary,
                               _guided_response, _provider)
from ehs_harness.checklist import retrieve_checks, load_checks
from ehs_harness.core import load_manifest, sha256_file


def fixture_docx(path: Path, legacy=False):
    img = path.parent / 'photo.png'
    Image.new('RGB', (220, 160), 'white').save(img)
    doc = Document()
    if legacy:
        table = doc.add_table(rows=2, cols=3)
        for i, x in enumerate(('sequence', 'historical answer', 'photo')):
            table.cell(0, i).text = ('\u5e8f\u53f7', '\u5b58\u5728\u9690\u60a3\u63cf\u8ff0', '\u9690\u60a3\u7167\u7247')[i]
        table.cell(1, 0).text = '1'
        table.cell(1, 1).text = 'SECRET_LEGACY_ANSWER_DO_NOT_SEND'
        table.cell(1, 2).paragraphs[0].add_run().add_picture(str(img), width=Inches(1))
    else:
        table = doc.add_table(rows=2, cols=7)
        head = ('\u5e8f\u53f7', '\u68c0\u67e5\u9879\u76ee\u548c\u5185\u5bb9',
                '\u4f9d\u636e\u6807\u51c6', '\u9884\u68c0\u67e5\u8bb0\u5f55',
                '\u5224\u65ad\u4f9d\u636e\uff08\u7167\u7247\uff09',
                '\u73b0\u573a\u7ed3\u8bba', '\u5907\u6ce8')
        for i, h in enumerate(head):
            table.cell(0, i).text = h
        table.cell(1, 0).text = '1'
        table.cell(1, 1).text = 'SECRET_PRECHECK_TEXT_NOT_FOR_BLIND_TEST'
        table.cell(1, 4).paragraphs[0].add_run().add_picture(str(img), width=Inches(1))
        table.cell(1, 5).text = '\u5f85\u6838\u5b9e'
    doc.save(path)
    return path


class MockProvider:
    def __init__(self, photo_id):
        self.calls = []
        mock = self
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers.get('Content-Length', '0'))
                payload = json.loads(self.rfile.read(size))
                mock.calls.append(payload)
                n = len(mock.calls)
                if n == 1:
                    content = {'scene_tags': ['egress'], 'visible_objects': ['door', 'diagonal bar']}
                elif n == 2:
                    # The open channel misses the doorway obstruction on purpose.
                    content = {'observations': []}
                else:
                    text = payload['messages'][1]['content'][0]['text']
                    questions = json.loads(text)['questions']
                    content = {'results': [{
                        'check_id': c['check_id'], 'photo_ids': [photo_id],
                        'status': 'abnormal_visible' if c['check_id'] == 'G01' else 'insufficient_evidence',
                        'visible_fact': 'doorway crossed by bar' if c['check_id'] == 'G01' else '',
                        'risk_candidate': 'obstructed passage' if c['check_id'] == 'G01' else '',
                        'uncertainty': 'whether door is an emergency exit is not established',
                        'on_site_checks': ['check doorway use and dimensions']
                    } for c in questions]}
                reply = json.dumps({'choices': [{'message': {'content': json.dumps(content)}}]}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)
            def log_message(self, *args):
                pass
        self.server = HTTPServer(('127.0.0.1', 0), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/v1'

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def test_general_check_always_covers_egress_obstruction():
    checks = retrieve_checks(['electrical'])
    assert checks[0]['id'] == 'G01'
    assert any(c['id'] == 'E01' for c in checks)
    assert len({c['id'] for c in load_checks()}) == 18


def test_no_model_pipeline_is_factual_and_preserves_source():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        source = fixture_docx(root / 'in.docx')
        before = sha256_file(source)
        result = run_pipeline(str(source), str(root / 'case'))
        assert result['execution'] == 'PREPARED_ONLY_NO_MODEL'
        assert result['status']['agent_ready'] == 0
        assert result['status']['accuracy'] is None
        assert result['status']['photos'] == 1
        assert sha256_file(source) == before
        review = json.loads((root / 'case' / 'agent_review_queue.json').read_text())
        assert review['items'][0]['open_candidates'] == []
        assert review['items'][0]['human_review']['decision'] == '\u5f85\u6838\u5b9e'
        with pytest.raises(ValueError, match='BOTH'):
            run_pipeline(str(source), str(root / 'case'), model='mock')


def test_guided_channel_recovers_open_visual_miss():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        source = fixture_docx(root / 'in.docx')
        work = root / 'case'
        run_pipeline(str(source), str(work))
        photo = load_manifest(work)['items'][0]['evidence'][0]['evidence_id']
        mock = MockProvider(photo)
        try:
            out = run_agent(str(work), base_url=mock.url, model='simulated-test-only', max_items=1)
            assert out['successful_items'] == 1
            assert len(mock.calls) == 3
            original = mock.calls[1]['messages'][1]['content'][0]['text']
            guided = mock.calls[2]['messages'][1]['content'][0]['text']
            assert 'questions' not in original
            assert 'questions' in guided
            assert 'SECRET_PRECHECK_TEXT' not in json.dumps(mock.calls)
            item = load_manifest(work)['items'][0]
            assert item['agent']['status'] == 'CANDIDATES_READY'
            assert item['agent']['open_candidates'] == []
            assert item['agent']['guided_visible_anomalies'] == 1
            assert item['agent']['guided_results'][0]['status'] == 'abnormal_visible'
            assert item['human_review']['decision'] == '\u5f85\u6838\u5b9e'
            assert item['agent']['legal_status'] == 'NOT_VERIFIED'
            # Completed evidence rows should not consume more calls unless rerun.
            run_agent(str(work), base_url=mock.url, model='simulated-test-only', max_items=1)
            assert len(mock.calls) == 3
        finally:
            mock.close()


def test_blind_answer_is_not_sent_to_model():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        source = fixture_docx(root / 'legacy.docx', legacy=True)
        work = root / 'case'
        answer = root / 'answers.json'
        out = run_pipeline(str(source), str(work), mode='benchmark', answers_path=str(answer))
        assert out['status']['photos'] == 1
        assert 'SECRET_LEGACY_ANSWER' not in json.dumps(load_manifest(work))
        photo = load_manifest(work)['items'][0]['evidence'][0]['evidence_id']
        mock = MockProvider(photo)
        try:
            run_agent(str(work), base_url=mock.url, model='mock')
            assert 'SECRET_LEGACY_ANSWER' not in json.dumps(mock.calls)
            assert 'SECRET_LEGACY_ANSWER' in answer.read_text()
            review = json.loads((work / 'agent_review_queue.json').read_text())
            assert review['items'][0]['open_candidates'] == []
        finally:
            mock.close()


def test_provider_refuses_unapproved_remote_and_bad_protocol():
    with pytest.raises(PermissionError):
        _provider('https://example.org/v1', 'model', api_key='x')
    with pytest.raises(ValueError, match='HTTPS'):
        _provider('http://example.org/v1', 'model', api_key='x', allow_remote=True)


def test_guided_rejects_fabricated_or_missing_check_ids():
    checks = retrieve_checks([])
    with pytest.raises(ValueError, match='missed checklist'):
        _guided_response({'results': []}, checks, {'real-id'})
    with pytest.raises(ValueError, match='Unknown check ID'):
        _guided_response({'results': [{'check_id': 'invented'}]}, checks, {'real-id'})


def test_photo_tampering_stops_inference_and_records_error():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        source=fixture_docx(root/'in.docx')
        work=root/'case'
        run_pipeline(str(source),str(work))
        manifest=load_manifest(work)
        photo=manifest['items'][0]['evidence'][0]
        (work/photo['file']).write_bytes(b'tampered')
        mock=MockProvider(photo['evidence_id'])
        try:
            result=run_agent(str(work),base_url=mock.url,model='mock')
            assert result['failed_items']
            assert len(mock.calls)==0
            assert load_manifest(work)['items'][0]['agent']['status']=='ERROR_REQUIRES_REVIEW'
        finally:
            mock.close()




def test_object_text_recovers_scene_when_classifier_omits_tag():
    selected = retrieve_checks([], ['transformer cabinet'])
    assert 'E01' in [x['id'] for x in selected]
    assert 'G01' in [x['id'] for x in selected]
    selected_zh = retrieve_checks([], ['\u53d8\u538b\u5668'])
    assert 'E02' in [x['id'] for x in selected_zh]
