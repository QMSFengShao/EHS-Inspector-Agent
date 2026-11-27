"""Offline/no-paid-API regression: explicitly identified stages and bilingual RAG."""
from unittest.mock import patch

import pytest

from demo_server.inference import _post_stage, _scene_prompt
from demo_server.rag_citations import RAG_MODEL_GUIDANCE, rag_model_guidance
from demo_server.responses_adapter import post_responses, token_budget

MODEL = {
    "api_type": "responses",
    "endpoint": "https://example.com/v1/responses",
    "model": "fake-model",
    "key": "non-secret-test",
}


class FakeResponse:
    status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return {"status": "completed", "output_text": '{"ok":true}'}


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("stage,cap", [
    ("scene", 4096),
    ("open", 16384),
    ("guided", 8192),
    ("generic", 32768),
])
def test_stage_token_budget_independent_of_prompt_text(stage, cap, language):
    # Deliberately no SCENE_PROMPT/OPEN_PROMPT prefixes.
    with patch("demo_server.responses_adapter.requests.post", return_value=FakeResponse()) as request:
        result = post_responses(MODEL, "A translated or amended prompt", [
            {"type": "text", "text": "mock"}
        ], stage=stage, language=language)
    assert result == {"ok": True}
    assert request.call_args.kwargs["json"]["max_output_tokens"] == cap
    assert request.call_args.kwargs["json"]["reasoning"]["effort"] == "max"
    assert token_budget(stage=stage, language=language) == cap


def test_reject_unsupported_stage_or_language():
    for kw in ({"stage": "invalid", "language": "zh"},
               {"stage": "scene", "language": "fr"}):
        with pytest.raises(ValueError):
            token_budget(**kw)


def test_bilingual_rag_guidance_has_one_consistent_language():
    zh = rag_model_guidance("zh")
    en = rag_model_guidance("en")
    assert "Respond in Simplified Chinese." in zh
    assert "Respond in English (US)." not in zh
    assert "Respond in English (US)." in en
    assert "Respond in Simplified Chinese." not in en
    assert "Respond in Simplified Chinese." not in RAG_MODEL_GUIDANCE
    assert "rag_reference_ids" in zh and "rag_reference_ids" in en


def test_scene_objects_language_while_preserving_enum_tokens():
    zh = _scene_prompt("zh")
    en = _scene_prompt("en")
    assert "visible_objects in Simplified Chinese" in zh
    assert "visible_objects in English" in en
    assert "scene_tags as the JSON enum tokens" in zh
    assert "scene_tags as the JSON enum tokens" in en


def test_response_stage_and_language_are_explicitly_forwarded(monkeypatch):
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(kwargs)
        return {"ok": True}

    monkeypatch.setattr("demo_server.inference._post_json", fake_post)
    result = _post_stage(MODEL, "changed prompt", [], timeout=90, stage="guided", language="en")
    assert result == {"ok": True}
    assert calls[0] == {"timeout": 90, "stage": "guided", "language": "en"}
    chat = dict(MODEL, api_type="chat")
    _post_stage(chat, "another prompt", [], timeout=30, stage="open", language="zh")
    assert calls[1] == {"timeout": 30}



def test_chinese_rag_guided_prompt_rewrite_still_uses_guided_cap(monkeypatch):
    """End-to-end (mock network): zh + RAG mutates prompt but never the stage cap.

    Regression for the former startswith(GUIDED_PROMPT) stage guessing.
    No paid API or network access.
    """
    import json
    from demo_server import inference, law_rag, legal_corpus, rag_citations
    from ehs_harness.agent import GUIDED_PROMPT

    article = {
        "source_id": "fire_law:28", "title": "中华人民共和国消防法",
        "clause": "第二十八条", "text": "第二十八条 不得堵塞疏散通道。",
        "official_url": "https://www.mem.gov.cn/example.html",
        "verification": "AWAITING_HUMAN_LEGAL_REVIEW",
        "applicability": "NOT_EVALUATED",
    }

    monkeypatch.setattr(law_rag, "retrieval_for_analysis", lambda *args, **kwargs: [])
    monkeypatch.setattr(law_rag, "status", lambda: {"ready": True})
    monkeypatch.setattr(legal_corpus, "corpus_status", lambda: {
        "ready": True, "documents_count": 1, "articles_count": 1,
    })

    def retrieve(subset, **kwargs):
        ids = {str(item["id"]): ["fire_law:28"] if item["id"] == "G01" else []
               for item in subset}
        return {
            "status": "RETRIEVED_FOR_HUMAN_REVIEW", "articles": [article],
            "allowed_by_check": ids,
        }

    monkeypatch.setattr(rag_citations, "retrieve_by_check", retrieve)
    captured = []

    class VisualResponse:
        status_code = 200

        def __init__(self, value):
            self.value = value

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "status": "completed",
                "output_text": json.dumps(self.value, ensure_ascii=False),
            }

    def mock_post(url, **kwargs):
        payload = kwargs["json"]
        captured.append(payload)
        instructions = payload["instructions"]
        if "scene classifier" in instructions:
            return VisualResponse({
                "scene_tags": ["general"],
                "visible_objects": ["安全出口"],
            })
        if "without any checklist" in instructions:
            return VisualResponse({"observations": []})

        user_payload = json.loads(payload["input"][0]["content"][0]["text"])
        return VisualResponse({
            "results": [{
                "check_id": question["check_id"], "photo_ids": [],
                "status": "not_in_frame", "visible_fact": "画面未覆盖",
                "risk_candidate": "", "uncertainty": "不能由照片判断",
                "on_site_checks": ["现场核查"],
                "rag_reference_ids": [],
            } for question in user_payload["questions"]]
        })

    with patch("demo_server.responses_adapter.requests.post", side_effect=mock_post):
        photo = inference.PreparedPhoto(b"image-placeholder", "hash1", "hash2", 100, 100)
        events = list(inference.run_demo(
            photo, provider={**MODEL, "remote": False},
            language="zh", law_rag_enabled=True,
        ))

    assert events[-1]["event"] == "result"
    result = events[-1]["data"]
    assert result["status"] == "CANDIDATES_READY"
    assert result["official_law_articles"]["articles"]
    assert result["law_verification"] == "NOT_RUN"

    # Prompt has been modified by .replace() AND RAG append, so old prefix
    # inference would choose 32768. Explicit stage still yields 8192.
    guided = [p for p in captured
              if "rag_references_for_review" in p["input"][0]["content"][0]["text"]]
    assert len(captured) == 3
    assert len(guided) == 1
    assert not guided[0]["instructions"].startswith(GUIDED_PROMPT)
    assert guided[0]["max_output_tokens"] == 8192
    assert "Respond in Simplified Chinese." in guided[0]["instructions"]
    assert "Respond in English (US)." not in guided[0]["instructions"]
    assert [p["max_output_tokens"] for p in captured] == [4096, 16384, 8192]
