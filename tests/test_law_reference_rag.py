"""No paid model calls. RAG must be sourced, optional, and legally non-binding."""
import io
import json
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient
from PIL import Image

from demo_server import inference
from demo_server.app import app
from demo_server import law_rag


def fixture_source(tmp_path: Path) -> Path:
    path = tmp_path / "test_source_2.docx"
    d = Document()
    d.add_paragraph("目录")
    d.add_paragraph("1.2.1 法律", style="Heading 3")
    d.add_paragraph("1.《中华人民共和国安全生产法》（主席令）")
    d.add_paragraph("1.2.2 行政法规", style="Heading 3")
    d.add_paragraph("1.《生产安全事故应急条例》（国务院令）")
    d.add_paragraph("1.2.3 部门规章及规范性文件", style="Heading 3")
    d.add_paragraph("1.《工贸企业重大事故隐患判定标准》")
    d.add_paragraph("1.2.4 标准规范", style="Heading 3")
    d.add_paragraph("1.《带式输送机安全规范》（GB 14784-2013）")
    d.add_paragraph("2.《固定式金属梯及平台安全要求 第3部分：工业防护栏杆及钢平台》（GB 4053.3-2025）")
    d.add_paragraph("1.3 其他依据", style="Heading 2")
    d.add_paragraph("1.《不应进入上一章节索引的内容》")
    d.save(path)
    return path


def test_build_and_search_source_only(tmp_path, monkeypatch):
    monkeypatch.setenv("EHS_LAW_RAG_INDEX", str(tmp_path/"private_catalog.json"))
    source = fixture_source(tmp_path)
    catalog = law_rag.build_catalog(source, source_name="synthetic-reference.docx")
    assert len(catalog["records"]) == 5
    assert catalog["source_name"] == "synthetic-reference.docx"
    assert all(v["verification"] == law_rag.SOURCE_STATUS for v in catalog["records"])
    assert not any("不应进入" in v["title"] for v in catalog["records"])
    result = law_rag.search("带式输送机夹点防护", top_k=3)
    assert result[0]["standard_codes"] == ["GB 14784-2013"]
    assert result[0]["source_section"] == "1.2.4"
    meta = law_rag.model_context(result)
    assert "source_excerpt" not in meta[0]
    assert "standard_codes" in meta[0]
    assert law_rag.status()["references_count"] == 5


def test_rag_search_api_and_missing_index(tmp_path, monkeypatch):
    monkeypatch.delenv("EHS_DEMO_ACCESS_CODE", raising=False)
    monkeypatch.setenv("EHS_LAW_RAG_INDEX", str(tmp_path/"no_index.json"))
    client = TestClient(app)
    empty = client.get("/api/law-rag/search", params={"q":"栏杆"})
    assert empty.status_code == 200 and empty.json()["references"] == []
    assert empty.json()["index"]["ready"] is False
    law_rag.build_catalog(fixture_source(tmp_path))
    ready = client.get("/api/law-rag/search", params={"q":"栏杆"})
    assert ready.status_code == 200
    assert any("防护栏杆" in x["title"] for x in ready.json()["references"])
    assert ready.json()["legal_validity"] == "NOT_INDEPENDENTLY_VERIFIED"
    assert client.get("/api/law-rag/search", params={"q":"a"*301}).status_code == 400


def test_rag_guided_prompt_uses_bibliographic_metadata_only(tmp_path, monkeypatch):
    monkeypatch.setenv("EHS_LAW_RAG_INDEX", str(tmp_path/"catalog.json"))
    law_rag.build_catalog(fixture_source(tmp_path))
    captured=[]
    def fake_post(provider,prompt,content,timeout=180):
        captured.append((prompt,content))
        if len(captured) == 1:
            return {"scene_tags":["machinery"],"visible_objects":["带式输送机"]}
        if len(captured) == 2:
            return {"observations":[]}
        questions = next(json.loads(x["text"])["questions"] for x in content if x.get("type")=="text")
        return {"results":[{
            "check_id":q["check_id"], "photo_ids":[],
            "status":"not_in_frame", "visible_fact":"未入镜",
            "risk_candidate":"","uncertainty":"不能凭照片确认",
            "on_site_checks":["现场核对"],
        } for q in questions]}

    monkeypatch.setattr(inference, "_post_json", fake_post)
    pic = io.BytesIO()
    Image.new("RGB",(160,100),(140,150,160)).save(pic,format="PNG")
    photo = inference.prepare_photo(pic.getvalue())
    provider={"model":"fake","remote":False,"key":"","endpoint":"http://test"}
    result = list(inference.run_demo(photo,provider=provider,law_rag_enabled=True))[-1]["data"]
    assert result["law_reference_rag"]["enabled"] is True
    assert result["law_reference_rag"]["verified_current_law"] is False
    assert result["law_reference_rag"]["references"]
    assert result["law_verification"] == "NOT_RUN"
    augmented = [json.loads(x["text"]) for prompt,content in captured[2:] for x in content
                 if x.get("type")=="text" and "questions" in x["text"]]
    assert any("unverified_source_reference_titles_only" in x for x in augmented)
    for item in augmented:
        for law in item.get("unverified_source_reference_titles_only",[]):
            assert "source_excerpt" not in law
            assert law["status"]=="UNVERIFIED_SOURCE_TEXT"
    assert any("NOT an authenticated legal text" in prompt for prompt,_ in captured[2:])
    assert all("unverified_source_reference_titles_only" not in str(c) for _,c in captured[:2])
    captured.clear()
    no_rag = list(inference.run_demo(photo,provider=provider,law_rag_enabled=False))[-1]["data"]
    assert no_rag["law_reference_rag"]["enabled"] is False
    assert no_rag["law_verification"] == "NOT_RUN"
