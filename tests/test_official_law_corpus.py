"""Offline regression for official-origin article corpus; no paid model calls."""
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient

from demo_server import legal_corpus
from demo_server.app import app


def source(url="https://www.mem.gov.cn/example/sample.html"):
    return {"id":"unit_law","title":"测试安全条例","category":"行政法规",
            "issuing_body":"测试部门","jurisdiction":"全国",
            "effective_from":"2023-01-01","official_url":url,
            "min_articles":3}


def html_page(missing=False):
    p3 = "" if missing else "<p>第三条 应当对安全设施加强检查。</p>"
    return ("""<html><head><meta charset="UTF-8"><title>测试安全条例</title></head><body><main>
    <h1>测试安全条例</h1>
    <p>发布单位：测试部门</p><p>发布日期：2023年</p><p>规范测试条文</p>
    <p>第一条 为了安全生产，建立检查制度。</p>
    <p>第二条 本规定适用于生产经营企业。</p>
    %s
    <p>第四条 应当对防护罩进行维护。</p>
    </main></body></html>""" % p3).encode("utf-8") + b"<!-- padding -->" * 100


def test_corpus_import_and_search(tmp_path, monkeypatch):
    monkeypatch.setenv("EHS_OFFICIAL_LAW_DB",str(tmp_path/"private"/"laws.sqlite3"))
    def fake_get(url, **kwargs):
        return SimpleNamespace(url=url,content=html_page(),
                               raise_for_status=lambda:None)
    import requests
    monkeypatch.setattr(requests,"get",fake_get)
    result=legal_corpus.import_source(source())
    assert result["articles"] == 4
    state=legal_corpus.corpus_status()
    assert state["documents_count"]==1 and state["articles_count"]==4
    hits=legal_corpus.search_articles("防护罩",limit=5,on_date="2026-11-15")
    assert len(hits)==1 and hits[0]["clause"]=="第四条"
    assert "防护罩" in hits[0]["text"]
    assert hits[0]["verification"]=="AWAITING_HUMAN_LEGAL_REVIEW"
    assert hits[0]["official_url"]==source()["official_url"]
    assert not legal_corpus.search_articles("防护罩",on_date="2020-01-01")
    assert legal_corpus.search_articles("防护罩",jurisdiction="山西")
    client=TestClient(app)
    res=client.get("/api/law-corpus/search",params={"q":"安全设施"})
    assert res.status_code==200 and res.json()["clauses"]


def test_unapproved_source_and_partial_doc_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("EHS_OFFICIAL_LAW_DB",str(tmp_path/"laws.sqlite3"))
    import requests
    monkeypatch.setattr(requests,"get",lambda url,**kwargs:SimpleNamespace(
        url=url,content=html_page(missing=True),raise_for_status=lambda:None))
    with pytest.raises(ValueError,match="incomplete|Cannot identify"):
        legal_corpus.import_source(source())
    with pytest.raises(ValueError,match="approved"):
        legal_corpus.import_source(source("https://evil.example/data"))
    assert legal_corpus.corpus_status()["articles_count"]==0


def test_validity_window_and_no_unreviewed_certification(tmp_path,monkeypatch):
    monkeypatch.setenv("EHS_OFFICIAL_LAW_DB",str(tmp_path/"laws.sqlite3"))
    import requests
    monkeypatch.setattr(requests,"get",lambda url,**kwargs:SimpleNamespace(
        url=url,content=html_page(),raise_for_status=lambda:None))
    data=source()
    data["effective_to"]="2024-12-31"
    legal_corpus.import_source(data)
    assert not legal_corpus.search_articles("防护罩",on_date="2026-11-15")
    assert len(legal_corpus.search_articles("防护罩",on_date="2024-01-01"))==1
    assert legal_corpus.corpus_status()["review_status"]=="AWAITING_HUMAN_LEGAL_REVIEW"
