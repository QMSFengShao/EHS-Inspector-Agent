import hashlib
import json
import tempfile
import zipfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from docx import Document
from docx.shared import Inches
from PIL import Image

from ehs_harness.core import ingest, review_item, export_reviewed_docx, load_manifest, sha256_file
from ehs_harness.vision import analyze_vision


def make_docx(root: Path, with_photo: bool = True):
    image_file = root / 'synthetic.png'
    im = Image.new('RGB', (160, 90), color='white')
    im.save(image_file)
    docx = root / 'input.docx'
    doc = Document()
    doc.add_paragraph('表6-2 生产工艺及设备、设施安全检查表')
    headers = ('序号', '检查项目和内容', '依据标准', '预检查记录',
               '判断依据（照片／资料）', '现场结论', '备注')
    table = doc.add_table(rows=3, cols=7)
    for i, h in enumerate(headers):
        table.cell(0, i).text = h
    for row_i in (1, 2):
        data = [str(row_i), f'测试检查项目 {row_i}', 'GB 1234-2026 第 1.2.3 条',
                '预检查内容未经现场验证', '', '待核实', '原备注保留']
        for c, value in zip(table.rows[row_i].cells, data):
            c.text = value
    if with_photo:
        table.cell(1, 4).paragraphs[0].add_run().add_picture(str(image_file), width=Inches(0.8))
    doc.save(docx)
    return docx


def test_ingest_and_export_preserves_source_and_other_parts():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source = make_docx(root)
        original_hash = sha256_file(source)
        work = root / 'case'
        manifest = ingest(str(source), str(work))
        assert len(manifest['tables']) == 1
        assert len(manifest['items']) == 2
        assert manifest['items'][0]['item_id'] == 't00-r001'
        assert len(manifest['items'][0]['evidence']) == 1
        assert len(manifest['items'][1]['evidence']) == 0
        photo = work / manifest['items'][0]['evidence'][0]['file']
        assert photo.is_file()
        assert hashlib.sha256(photo.read_bytes()).hexdigest() == manifest['items'][0]['evidence'][0]['sha256']
        assert manifest['items'][0]['vision']['status'] == 'NOT_RUN'
        assert manifest['items'][1]['vision']['status'] == 'NO_IMAGE'
        assert manifest['items'][0]['legal_validation']['status'] == 'UNVERIFIED_SOURCE_TEXT'
        with pytest.raises(ValueError, match='No human-confirmed'):
            export_reviewed_docx(str(work), str(root / 'too-early.docx'))
        with pytest.raises(ValueError, match='requires a named human'):
            review_item(str(work), 't00-r001', '不符合', '', '')
        review_item(str(work), 't00-r001', '不符合', '测试审核员', '照片内容已人工验证')
        out = root / 'final.docx'
        result = export_reviewed_docx(str(work), str(out))
        assert result['reviewed_count'] == 1
        assert sha256_file(source) == original_hash
        updated = Document(out)
        assert updated.tables[0].cell(1, 5).text == '不符合'
        assert updated.tables[0].cell(2, 5).text == '待核实'
        assert updated.tables[0].cell(1, 6).text == '原备注保留'
        assert len(updated.inline_shapes) == 1
        with zipfile.ZipFile(source) as a, zipfile.ZipFile(out) as b:
            assert a.namelist() == b.namelist()
            assert all(a.read(n) == b.read(n) for n in a.namelist() if n != 'word/document.xml')


def test_input_mutation_is_detected():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source = make_docx(root, False)
        work = root / 'case'
        ingest(str(source), str(work))
        review_item(str(work), 't00-r001', '符合', '审核员', '人工现场测量记录')
        source.write_bytes(source.read_bytes() + b'X')
        with pytest.raises(ValueError, match='Source DOCX changed'):
            export_reviewed_docx(str(work), str(root / 'final.docx'))


def test_provider_requires_explicit_optin():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source = make_docx(root)
        work = root / 'case'
        ingest(str(source), str(work))
        with pytest.raises(ValueError, match='EHS_VISION_BASE_URL'):
            analyze_vision(str(work), base_url='', model='', api_key='')
        with pytest.raises(PermissionError, match='--allow-remote'):
            analyze_vision(str(work), base_url='https://example.org/v1', model='example', api_key='123')
        with pytest.raises(ValueError, match='HTTPS'):
            analyze_vision(str(work), base_url='http://example.org/v1', model='example', allow_remote=True)


def test_vision_adapter_mockserver_returns_candidates_not_decisions():
    received = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers.get('Content-Length', '0'))
            payload = json.loads(self.rfile.read(size))
            received.append(payload)
            content = json.dumps({'observations': [{
                'photo_id': 't00-r001-e01',
                'visible_fact': '仅看到白色测试图片',
                'risk_candidate': '无法确定危险源',
                'uncertainty': '测试图不具备真实现场信息',
                'on_site_checks': ['由现场人员核查']
            }]}, ensure_ascii=False)
            out = json.dumps({'choices': [{'message': {'content': content}}]}).encode('utf8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        def log_message(self, *args):
            return
    server = HTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = make_docx(root)
            work = root / 'case'
            ingest(str(source), str(work))
            result = analyze_vision(str(work), base_url=f'http://127.0.0.1:{server.server_port}/v1', model='mock')
            assert result['analyzed_items'] == 1
            assert len(received) == 1
            assert received[0]['messages'][1]['content'][2]['type'] == 'image_url'
            item = load_manifest(work)['items'][0]
            assert item['vision']['status'] == 'CANDIDATES_ONLY'
            assert item['vision']['observations'][0]['risk_candidate'] == '无法确定危险源'
            assert item['human_review']['decision'] == '待核实'
    finally:
        server.shutdown()
        server.server_close()




def test_law_catalog_does_not_create_authoritative_conclusion():
    from ehs_harness.law import verify_law_catalog
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source = make_docx(root, False)
        work = root / 'case'
        ingest(str(source), str(work))
        catalog = root / 'catalog.json'
        catalog.write_text(json.dumps({'clauses': [{
            'key': 'sample-clause', 'standard_code': 'GB 1234-2026', 'clause': '第1.2.3条',
            'exact_text': '测试文本，不是真实法规', 'official_url': 'https://example.org/official',
            'valid_from': '2026-01-01', 'verified_by': '测试人员', 'verified_on': '2026-01-01'
        }]}), encoding='utf8')
        result = verify_law_catalog(str(work), str(catalog), '2026-11-11')
        assert result['matched_items'] == 2
        item = load_manifest(work)['items'][0]
        assert item['legal_validation']['status'] == 'CURATED_MATCH_REQUIRES_APPLICABILITY_REVIEW'
        assert item['human_review']['decision'] == '待核实'
        # A rule activated after the inspection date must not be treated as applicable.
        result2 = verify_law_catalog(str(work), str(catalog), '2025-11-11')
        assert result2['matched_items'] == 0
