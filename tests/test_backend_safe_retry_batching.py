"""Backend minimal stability: no paid calls, no ambiguous replay, bounded guided batches."""
import json
from unittest.mock import patch

import pytest
import requests
from urllib3.exceptions import NewConnectionError

from demo_server import inference
from demo_server.responses_adapter import post_responses
from demo_server.upstream_retry import send_with_safe_retry
from ehs_harness.checklist import load_checks


def response(code=200, retry_after=None, body=None):
    r = requests.Response()
    r.status_code = code
    r.url = "https://example.com/v1/responses"
    r._content = (body or '{"status":"completed","output_text":"{\\"ok\\":true}"}').encode()
    r._content_consumed = True  # requests.post(stream=False) reads the body before returning.
    if retry_after is not None:
        r.headers["Retry-After"] = retry_after
    return r


def test_safe_retry_only_on_preconnect_timeout():
    calls = []

    def send():
        calls.append(1)
        if len(calls) == 1:
            raise requests.exceptions.ConnectTimeout("No connection established")
        return response()

    pauses = []
    assert send_with_safe_retry(send, sleep=pauses.append).status_code == 200
    assert len(calls) == 2
    assert pauses == [0.3]


def test_preconnect_connection_error_safe_but_eof_ambiguous():
    calls = [0]

    def before_connect():
        calls[0] += 1
        if calls[0] == 1:
            raise requests.exceptions.ConnectionError(NewConnectionError(None, "connection refused"))
        return response()

    assert send_with_safe_retry(before_connect, sleep=lambda _: None).ok
    assert calls[0] == 2

    for failure in (requests.exceptions.ConnectionError("Remote end closed after writing"),
                    requests.exceptions.ReadTimeout("Waiting for accepted inference"),
                    requests.exceptions.SSLError("TLS failure; request acceptance unknown")):
        counts = [0]

        def ambiguous():
            counts[0] += 1
            raise failure

        with pytest.raises(requests.exceptions.RequestException):
            send_with_safe_retry(ambiguous, sleep=lambda _: None)
        assert counts[0] == 1


def test_one_429_retry_with_small_retry_after_only():
    calls = [0]

    def limited():
        calls[0] += 1
        return response(429, "0") if calls[0] == 1 else response(200)

    assert send_with_safe_retry(limited, sleep=lambda _: None).status_code == 200
    assert calls[0] == 2

    for status, header in ((429, "600"), (429, "Mon, 01 Dec 2026 08:00:00 GMT"),
                           (503, None), (504, None)):
        calls[0] = 0

        def refuse():
            calls[0] += 1
            return response(status, header)

        assert send_with_safe_retry(refuse, sleep=lambda _: None).status_code == status
        assert calls[0] == 1


def test_chat_and_responses_use_safe_send(monkeypatch):
    chat = {"model": "fake-chat", "key": "mock", "endpoint": "https://example.com/v1/chat/completions"}
    calls = [0]

    def send_chat(*args, **kwargs):
        calls[0] += 1
        return response(429, "0") if calls[0] == 1 else response(
            200, body='{"choices":[{"message":{"content":"{\\"ok\\":true}"}}]}')

    monkeypatch.setattr(inference.requests, "post", send_chat)
    monkeypatch.setattr("demo_server.upstream_retry.time.sleep", lambda _: None)
    assert inference._post_json(chat, "mock", [{"type": "text", "text": "x"}]) == {"ok": True}
    assert calls[0] == 2
    calls[0] = 0

    def send_responses(*args, **kwargs):
        calls[0] += 1
        return response(429, "0") if calls[0] == 1 else response(200)

    monkeypatch.setattr("demo_server.responses_adapter.requests.post", send_responses)
    provider = dict(chat, api_type="responses")
    assert post_responses(provider, "mock", [{"type": "text", "text": "x"}],
                          stage="guided", language="zh") == {"ok": True}
    assert calls[0] == 2


def test_grouped_checks_preserve_order_and_bound_calls():
    checks = load_checks()
    groups = inference._guided_batches(checks[:14], size_hint=5)
    assert 1 <= len(groups) <= 4
    assert [x["id"] for batch in groups for x in batch] == [x["id"] for x in checks[:14]]
    assert len(groups) < 7  # previous two-at-a-time behavior


def test_guided_stage_no_more_than_four_requests(monkeypatch):
    guided_calls = []
    def fake_model(provider, prompt, content, timeout=360):
        payload = next((json.loads(x["text"]) for x in content if x.get("type") == "text"
                        and x["text"].startswith("{")), None)
        if payload and "questions" in payload:
            questions = payload["questions"]
            guided_calls.append([x["check_id"] for x in questions])
            return {"results": [
                {"check_id": q["check_id"], "photo_ids": [],
                 "status": "not_in_frame", "visible_fact": "画面未覆盖",
                 "risk_candidate": "", "uncertainty": "无法核验",
                 "on_site_checks": ["继续现场核实"]}
                for q in questions
            ]}
        if "scene classifier" in prompt:
            return {"scene_tags": ["general", "machinery", "electrical", "fire", "egress"],
                    "visible_objects": ["输送机", "配电柜", "消防栓", "安全出口"]}
        return {"observations": []}
    monkeypatch.setattr(inference, "_post_json", fake_model)
    photo = inference.PreparedPhoto(b"test-image", "norm-hash", "orig-hash", 100, 100)
    events = list(inference.run_demo(
        photo, provider={"model": "fake", "remote": False}, law_rag_enabled=False))
    result = events[-1]["data"]
    assert 1 <= len(guided_calls) <= 4
    assert result["status"] == "CANDIDATES_READY"
    assert len(result["guided_results"]) == len(result["checks"])
    assert [cid for group in guided_calls for cid in group] == [
        x["id"] for x in result["checks"]]
    progress = [x for x in events if x["event"] == "progress"]
    assert progress[-1]["current"] == len(result["checks"])
    assert progress[-1]["total"] == len(result["checks"])
