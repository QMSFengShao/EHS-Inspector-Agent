"""Regression: generic demo contains no project-specific fixed table or endpoint."""
from pathlib import Path
from fastapi.testclient import TestClient
from demo_server.app import app

ROOT=Path(__file__).resolve().parents[1]

def test_generic_page_has_no_fixed_project_checklist():
    with TestClient(app) as client:
        r=client.get('/')
        assert r.status_code==200
        assert '<span class="ehs-version">v0.5.1</span>' in r.text
        assert 'table62' not in r.text
        assert '表6-2' not in r.text
        assert 'id="reviewNotes"' in r.text
        assert client.get('/assets/table62_review.js').status_code==404
        assert client.get('/api/table-6-2/template').status_code==404
        assert client.post('/api/table-6-2/export',json={}).status_code==404

def test_frontend_has_no_legacy_review_activation():
    source=(ROOT/'demo_server/static/app.js').read_text(encoding='utf-8')
    assert 'EHS62' not in source
    assert 'table62' not in source
    assert 'function resetInspection()' in source
    assert "ui.batchItems=[];ui.activeUpload=-1;ui.file=null" in source
    assert "async function setMode(mode)" in source
    assert "$('reviewNotes').value=''" in source
