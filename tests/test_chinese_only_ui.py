from pathlib import Path
from fastapi.testclient import TestClient
from demo_server.app import app


def test_public_ui_is_chinese_only():
    client = TestClient(app)
    for url in ('/', '/?lang=en', '/workbench?lang=en'):
        response = client.get(url)
        assert response.status_code == 200
        assert 'lang="zh-CN"' in response.text
        assert 'data-language=' not in response.text
        assert 'language-switch' not in response.text
        assert '/assets/i18n.' not in response.text
    for url in ('/assets/i18n.js', '/assets/i18n.css'):
        assert client.get(url).status_code == 404
    worker = client.get('/offline-sw.js').text
    assert 'ehs-offline-shell-20261125-zh-r20-audit-repair' in worker
    assert '/assets/i18n.' not in worker
    root = Path(__file__).resolve().parents[1] / 'demo_server' / 'static'
    assert "responseLanguage:'zh'," in (root/'app.js').read_text(encoding='utf-8')
    assert "document_language:'zh'," in (root/'workbench.js').read_text(encoding='utf-8')
    assert (root/'i18n.js').is_file()
    assert (root/'i18n.css').is_file()
