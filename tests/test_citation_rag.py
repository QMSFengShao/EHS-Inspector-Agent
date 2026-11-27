"""Regression: RAG citations must be retrieved, relevant, and check-bound.

Tests never call paid model APIs or require the user's private live corpus.
"""
import io
import json
from pathlib import Path
from PIL import Image

from demo_server import inference, legal_corpus, law_rag
from demo_server.rag_citations import retrieve_by_check,bind_model_references


def article(sid,title,clause,body):
    return {"source_id":sid,"title":title,"clause":clause,
            "text":body,"official_url":"https://www.mem.gov.cn/example.html",
            "verification":"AWAITING_HUMAN_LEGAL_REVIEW",
            "applicability":"NOT_EVALUATED"}


FIRE=article("fire_law:28","中华人民共和国消防法","第二十八条",
  "第二十八条 不得占用、堵塞、封闭疏散通道、安全出口。")
FIRE_DUTY=article("fire_law:16","中华人民共和国消防法","第十六条",
  "第十六条 单位应保障安全出口、疏散通道畅通。")
MACH=article("safe_prod:36","中华人民共和国安全生产法","第三十六条",
  "第三十六条 安全设备应当符合要求，防护装置应维护。")
PRESSURE=article("special_equip_law:39","中华人民共和国特种设备安全法","第三十九条",
  "第三十九条 特种设备使用单位应定期校验压力容器安全附件。")
BAD=article("special_equip_reg:14","特种设备安全监察条例","第十四条",
  "第十四条 压力容器安全附件的制造单位应当依法取得制造许可。")
TITLE_ONLY=article("fire_law:18","中华人民共和国消防法","第十八条",
  "第十八条 关于两个以上单位共用建筑物的管理。")


def isolated_retrieval(monkeypatch):
    monkeypatch.setattr(legal_corpus,"corpus_status",lambda:{"ready":True,"articles_count":6})
    candidates=[FIRE,FIRE_DUTY,MACH,PRESSURE,BAD,TITLE_ONLY]
    def search(term,limit=12,**kwargs):
        # Reflect the low-level search: it may return title-only matches.
        return [x for x in candidates
                if term in x["text"] or term in x["title"]][:limit]
    monkeypatch.setattr(legal_corpus,"search_articles",search)


def test_scope_filter_and_coverage_first(monkeypatch):
    isolated_retrieval(monkeypatch)
    checks=[{"id":"G01","question":"安全出口通道是否受阻"},
            {"id":"M01","question":"机械旋转防护装置"},
            {"id":"P01","question":"储气罐安全附件"}]
    result=retrieve_by_check(checks)
    assert result["status"]=="RETRIEVED_FOR_HUMAN_REVIEW"
    assert result["allowed_by_check"]["G01"][:1]==["fire_law:28"]
    assert result["allowed_by_check"]["M01"]==["safe_prod:36"]
    assert result["allowed_by_check"]["P01"]==["special_equip_law:39"]
    ids={x["source_id"] for x in result["articles"]}
    assert "special_equip_reg:14" not in ids
    assert "fire_law:18" not in ids
    empty=retrieve_by_check([{"id":"S02","question":"粉尘爆炸"}])
    assert empty["status"]=="NO_RELEVANT_ARTICLE_FOUND"
    assert not empty["articles"]


def test_model_unknown_or_cross_check_citations_cannot_pass():
    subset={"articles":[FIRE,MACH],
            "allowed_by_check":{"G01":["fire_law:28"],"M01":["safe_prod:36"]}}
    checked=[
      {"check_id":"G01","status":"abnormal_visible"},
      {"check_id":"M01","status":"no_abnormality_visible"},
    ]
    raw=[
      {"check_id":"G01","rag_reference_ids":["fire_law:28","fake:999","safe_prod:36","fire_law:28"]},
      {"check_id":"M01","rag_reference_ids":["safe_prod:36"]},
    ]
    result,rejected=bind_model_references(raw,checked,subset)
    assert rejected==4
    assert [x["source_id"] for x in result[0]["rag_citations"]]==["fire_law:28"]
    assert result[1]["rag_citations"]==[]
    assert result[0]["rag_citations"][0]["citation_status"]=="RAG_CANDIDATE_NOT_LEGAL_CONCLUSION"
    assert result[1]["rag_citation_status"]=="NO_SOURCE_SELECTED_OR_SUPPORTED"
    # Unsupported citations embedded in ordinary prose must also be blocked.
    no_safety=[{"check_id":"G01","status":"abnormal_visible",
                "visible_fact":"照片有横杆",
                "risk_candidate":"已违反《消防法》第二十八条",
                "uncertainty":"仍须现场验证",
                "on_site_checks":["依照GB 12345-2020处理"]}]
    sanitized,_=bind_model_references(
        [{"check_id":"G01","rag_reference_ids":["fire_law:28"]}],
        no_safety,subset)
    assert sanitized[0]["model_legal_text_filtered"] is True
    assert "第二十八条" not in sanitized[0]["risk_candidate"]
    assert "GB 12345" not in sanitized[0]["on_site_checks"][0]
    assert sanitized[0]["rag_citations"][0]["source_id"]=="fire_law:28"


def test_inference_sends_research_refs_only_after_blind_pass(monkeypatch,tmp_path):
    isolated_retrieval(monkeypatch)
    monkeypatch.setenv("EHS_LAW_RAG_INDEX",str(tmp_path/"missing-old-index.json"))
    call_log=[]
    def fake_post(provider,prompt,content,timeout=180):
        call_log.append((prompt,content))
        if len(call_log)==1:
            return {"scene_tags":["egress"],"visible_objects":["安全出口"]}
        if len(call_log)==2:
            return {"observations":[{
                "photo_id":"demo-photo-01",
                "visible_fact":"出口附近有横杆",
                "risk_candidate":"通行可能受到限制",
                "uncertainty":"无法确认是否阻挡正常开门",
                "on_site_checks":["核实门的用途和开启功能"],
            }]}
        payload=next(json.loads(x["text"]) for x in content if x.get("type")=="text"
                     and x["text"].startswith("{"))
        assert "rag_references_for_review" in payload
        # Some checks intentionally have no relevant law in this corpus.
        allowed=payload["allowed_by_check"]
        return {"results":[{
            "check_id":q["check_id"],"photo_ids":["demo-photo-01"],
            "status":"abnormal_visible","visible_fact":"出口附近有横杆",
            "risk_candidate":"疑似阻挡","uncertainty":"仍需功能测试",
            "on_site_checks":["现场检查"],
            "rag_reference_ids":allowed.get(q["check_id"],[])[:1]+["fake-law:999"],
        } for q in payload["questions"]]}
    monkeypatch.setattr(inference,"_post_json",fake_post)
    pic=io.BytesIO()
    Image.new("RGB",(150,120),(125,130,145)).save(pic,format="PNG")
    photo=inference.prepare_photo(pic.getvalue())
    provider={"model":"fake","remote":False,"endpoint":"http://test","key":""}
    result=list(inference.run_demo(photo,provider=provider,law_rag_enabled=True))[-1]["data"]
    assert all("rag_references_for_review" not in str(c)
               for _,content in call_log[:2] for c in content
               if c["type"]=="text")
    assert result["official_law_articles"]["citation_policy"]=="ONLY_ALLOWLISTED_RAG_IDS_RESEARCH_ONLY"
    assert result["official_law_articles"]["rejected_source_ids"]>=1
    for row in result["guided_results"]:
        for source in row.get("rag_citations",[]):
            assert source["source_id"] in result["official_law_articles"]["retrieval_by_check"][row["check_id"]]
            assert source["verification"]=="AWAITING_HUMAN_LEGAL_REVIEW"
            assert source["citation_status"]=="RAG_CANDIDATE_NOT_LEGAL_CONCLUSION"
    assert result["law_verification"]=="NOT_RUN"
    assert any("rag_reference_ids" in prompt for prompt,_ in call_log[2:])
    assert result["official_law_articles"]["model_selected_checks"]>=1


def test_no_database_or_no_selection_does_not_forge_citation(monkeypatch,tmp_path):
    monkeypatch.setattr(legal_corpus,"corpus_status",lambda:{"ready":False})
    subset=retrieve_by_check([{"id":"G01","question":"疏散通道"}])
    assert subset["status"]=="CORPUS_UNAVAILABLE"
    assert subset["articles"]==[]
    checked=[{"check_id":"G01","status":"abnormal_visible"}]
    verified,rejected=bind_model_references(
        [{"check_id":"G01","rag_reference_ids":["fire_law:28"]}],checked,subset)
    assert not verified[0]["rag_citations"] and rejected==1


def test_frontend_allows_official_only_rag(tmp_path):
    js=(Path(__file__).resolve().parents[1]/"demo_server"/"static"/"app.js").read_text(encoding="utf-8")
    assert "Boolean(ui.sourceRag?.ready||ui.officialRag?.ready)&&$('ragToggle').checked" in js
    assert "item.rag_citations" in js
    assert "ui.ragPreferenceInitialized" in js
