"""Regression tests for audit EHS-03/04/06/07/10, no live model calls."""
import io
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from demo_server import inference, equipment_screen, legal_corpus, law_rag
from demo_server.app import app
from demo_server.rag_citations import filter_model_candidate_text

@pytest.mark.parametrize("language,claim,withholds,fact",[
    ("zh","已确认违法","无法认定违法","地面有积水"),
    ("zh","符合国家安全标准","无法判断合规","设备外壳有破损"),
    ("en","Confirmed legal violation","Cannot determine compliance","Water is visible on the floor"),
    ("en","The equipment is fully compliant","Cannot confirm a legal violation","The guard is missing"),
])
def test_prose_preserves_facts_and_non_determination(language,claim,withholds,fact):
    sep="。" if language=="zh" else ". "
    text=fact+sep+claim+sep+withholds
    result,filtered=filter_model_candidate_text(text,language)
    assert filtered and claim not in result
    assert fact in result and withholds in result
    assert filter_model_candidate_text(result,language)[0]==result

@pytest.mark.parametrize("language,rag",[(l,r) for l in ("zh","en") for r in (False,True)])
def test_both_channels_long_object_list_api(monkeypatch,language,rag):
    calls=[]
    monkeypatch.setenv("EHS_VISION_BASE_URL","http://127.0.0.1:1/v1")
    monkeypatch.setenv("EHS_VISION_MODEL","synthetic-test")
    monkeypatch.setenv("EHS_DEMO_ACCESS_CODE","")
    monkeypatch.setattr("demo_server.app._take_budget",lambda mode:True)
    monkeypatch.setattr(legal_corpus,"corpus_status",lambda:{"ready":True,"articles_count":0})
    monkeypatch.setattr("demo_server.app.corpus_status",lambda:{"ready":True,"articles_count":0})
    monkeypatch.setattr(law_rag,"status",lambda:{"ready":False})
    monkeypatch.setattr(legal_corpus,"search_articles",lambda *a,**k:[])
    monkeypatch.setattr(law_rag,"retrieval_for_analysis",lambda *a,**k:[])
    objects=[f"{i:02}号输送设备机旁操作箱及其连接的就地电气控制柜" for i in range(30)]
    claim="已确认违法" if language=="zh" else "Confirmed legal violation"
    fact="照片可见电气箱" if language=="zh" else "Electrical enclosure visible"
    row={"visible_fact":fact,"risk_candidate":claim,"uncertainty":"待核实" if language=="zh" else "Verify onsite","on_site_checks":["核实"] if language=="zh" else ["Inspect onsite"]}
    def fake(p,prompt,items,**kw):
        stage=kw["stage"];calls.append(stage)
        if stage=="scene":return {"scene_tags":["general"],"visible_objects":objects}
        if stage=="open":return {"observations":[{"photo_id":inference.PHOTO_ID,**row}]}
        payload=next(json.loads(x["text"]) for x in items if x["type"]=="text" and x["text"].startswith("{"))
        return {"results":[dict(row,check_id=q["check_id"],status="insufficient_evidence",photo_ids=[],rag_reference_ids=[]) for q in payload["questions"]]}
    monkeypatch.setattr(inference,"_post_stage",fake)
    f=io.BytesIO();Image.new("RGB",(180,120)).save(f,"PNG")
    response=TestClient(app).post("/api/analyze",data={"rights_confirmed":"true","response_language":language,"law_rag_enabled":str(rag).lower()},files={"image":("synthetic.png",f.getvalue(),"image/png")})
    assert response.status_code==200,response.text
    event=[json.loads(line) for line in response.text.splitlines()][-1]
    assert event["event"]=="result",event
    data=event["data"]
    assert data["visible_objects"]==objects
    assert len(data["guided_results"])>0
    for r in data["open_candidates"]+data["guided_results"]:
        assert r["model_legal_text_filtered"]
        assert claim not in r["risk_candidate"]
        assert r["visible_fact"]==fact
    assert data["equipment_catalog_screening"]["objects_screened"]==30
    assert calls.count("scene")==1 and calls.count("open")==1

def test_optional_screening_deduplicated_and_partial_failure(monkeypatch):
    original=equipment_screen.screen_equipment
    def faulty(payload):
        if payload["equipment_name"]=="fail":raise FileNotFoundError("synthetic")
        return original(payload)
    monkeypatch.setattr(equipment_screen,"screen_equipment",faulty)
    row=equipment_screen.suggest_from_visual_objects(["颚式破碎机","fail","颚式破碎机","x"*500])
    assert row["objects_screened"]==3
    assert row["screening_status"]=="PARTIAL_SCREENING_NEEDS_REVIEW"
    assert row["screening_errors"]==[{"object_index":2,"error_type":"FileNotFoundError"}]
    ids=[x["catalog_item_id"] for x in row["matches"]]
    assert len(ids)==len(set(ids))
    assert row["final_illegal_determination"]=="NOT_PERFORMED"

def test_readiness_and_packaging_without_private_data(tmp_path,monkeypatch):
    import run_demo,package_release_v051
    page=TestClient(app).get("/").content
    class Reply:
        status=200
        def __init__(self,body):self.body=body
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,n):return self.body[:n]
    class Opener:
        def __init__(self,body):self.body=body
        def open(self,*args,**kw):return Reply(self.body)
    monkeypatch.setattr(run_demo.urllib.request,"build_opener",lambda *a:Opener(page))
    assert run_demo._is_ehs_ready("http://127.0.0.1:1/")
    monkeypatch.setattr(run_demo.urllib.request,"build_opener",lambda *a:Opener(b"<html>wrong server</html>"))
    assert not run_demo._is_ehs_ready("http://127.0.0.1:1/")
    from zipfile import ZipFile
    target=tmp_path/"release.zip"
    package_release_v051.build(target)
    with ZipFile(target) as z:
        names=set(z.namelist())
        assert not any(n==".env" or "backups/" in n or "logs/" in n or n.endswith((".sqlite3",".db",".docx")) for n in names)
        assert "docs/equipment_watchlist_v051.json" in names
        for asset in ("offline_store.js","offline_integration.js","offline_zip.js","offline-sw.js","app.js"):
            assert "demo_server/static/"+asset in names
        assert z.testzip() is None
    with pytest.raises(FileExistsError):package_release_v051.build(target)
