"""Legal-reference retrieval != binding legal compliance assessment. No external APIs."""
import json
from unittest.mock import patch

from demo_server import app, inference


def test_status_distinguishes_retrieval_from_applicability(monkeypatch):
    monkeypatch.setattr(app, "corpus_status", lambda: {
        "ready": True, "documents_count": 20, "articles_count": 1336})
    monkeypatch.setattr(app, "law_rag_status", lambda: {"ready": True})
    snapshot = app.status()
    assert snapshot["legal_rag"] == "CANDIDATE_RETRIEVAL_AVAILABLE"
    assert snapshot["legal_applicability_review"] == "HUMAN_REVIEW_REQUIRED"
    assert snapshot["official_article_corpus"]["articles_count"] == 1336

    monkeypatch.setattr(app, "corpus_status", lambda: {"ready": False})
    assert app.status()["legal_rag"] == "SOURCE_TITLES_ONLY"
    monkeypatch.setattr(app, "law_rag_status", lambda: {"ready": False})
    assert app.status()["legal_rag"] == "UNAVAILABLE"


def test_result_legacy_field_and_new_retrieval_state(monkeypatch):
    def fake_model(provider, prompt, content, timeout=360):
        data = next((json.loads(x["text"]) for x in content if x.get("type") == "text"
                     and x["text"].startswith("{")), None)
        if data and "questions" in data:
            return {"results": [{
                "check_id": q["check_id"], "photo_ids": [],
                "status": "not_in_frame", "visible_fact": "未覆盖",
                "risk_candidate": "", "uncertainty": "未知",
                "on_site_checks": ["建议核实。；", "现场查看。。；"]
            } for q in data["questions"]]}
        if "scene classifier" in prompt:
            return {"scene_tags": ["general"], "visible_objects": ["工业出入口"]}
        return {"observations": [{
            "photo_id": inference.PHOTO_ID,
            "visible_fact": "有支撑结构",
            "risk_candidate": "是否阻挡需现场核实",
            "uncertainty": "仅单张照片",
            "on_site_checks": ["注意观察。；", "再看一次；；"]
        }]}
    monkeypatch.setattr(inference, "_post_json", fake_model)
    photo = inference.PreparedPhoto(b"placeholder", "sha", "sha-original", 100, 100)
    events = list(inference.run_demo(photo, provider={"model": "fake", "remote": False},
                                     law_rag_enabled=False))
    data = events[-1]["data"]
    assert data["law_verification"] == "NOT_RUN"  # Backward compatibility.
    assert data["law_reference_retrieval_status"] == "DISABLED"
    assert data["legal_applicability_review"] == "HUMAN_REVIEW_REQUIRED"
    assert data["official_law_articles"]["retrieval_status"] == "DISABLED"
    assert data["open_candidates"][0]["on_site_checks"] == [
        "注意观察", "再看一次"]
    assert all(not item.endswith(("。", "；", ";"))
               for row in data["guided_results"]
               for item in row["on_site_checks"])
    assert len(data["checks"]) == len(data["guided_results"])


def test_local_cleaner_joins_without_double_punctuation():
    src = ["现场检查。；", "核对铭牌；；", "继续查阅。", "继续确认；"]
    out = inference._clean_site_checks(src)
    assert "。；" not in "；".join(out)
    assert "；；" not in "；".join(out)
    assert out == ["现场检查", "核对铭牌", "继续查阅", "继续确认"]
