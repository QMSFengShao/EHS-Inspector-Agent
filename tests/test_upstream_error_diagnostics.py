"""Verify safe passive upstream diagnostics without external model calls."""
import json
from http.client import RemoteDisconnected
from urllib3.exceptions import ProtocolError, NewConnectionError

import pytest
import requests

from demo_server import diagnostics, inference


@pytest.mark.parametrize(
    "error,expected",
    [
        (requests.exceptions.ReadTimeout("private_path_and_key"), "read_timeout"),
        (requests.exceptions.ConnectTimeout("private_path_and_key"), "connect_timeout"),
        (requests.exceptions.SSLError("private_path_and_key"), "tls_failure"),
        (requests.exceptions.ConnectionError(
            ProtocolError("Connection aborted.", RemoteDisconnected("upstream closed"))),
         "remote_closed"),
        (requests.exceptions.ConnectionError(ConnectionResetError(10054, "secret")),
         "connection_reset"),
        (requests.exceptions.ConnectionError(ConnectionRefusedError(10061, "secret")),
         "connection_refused"),
        (requests.exceptions.ConnectionError(NewConnectionError(None, "secret")),
         "preconnect_failure"),
        (requests.exceptions.ConnectionError("Authorization: Bearer secret-key"),
         "connection_error_unspecified"),
        (ValueError("other error"), "not_transport"),
    ],
)
def test_transport_categories_are_sanitized(error, expected):
    assert diagnostics.transport_kind(error) == expected
    assert diagnostics.transport_kind(error) in diagnostics._TRANSPORT_KINDS


def test_record_failure_logs_only_whitelisted_hint_and_timing(tmp_path, monkeypatch):
    log = tmp_path / "errors.jsonl"
    monkeypatch.setattr(diagnostics, "_LOG_FILE", log)
    diagnostics.record_failure(
        code="UPSTREAM_CONNECT_FAILURE", stage=3, model="mock-model",
        transport="remote_closed", stage_elapsed_seconds=60.9981)
    log_row = json.loads(log.read_text(encoding="utf-8"))
    assert log_row["transport_kind"] == "remote_closed"
    assert log_row["stage_elapsed_seconds"] == 61.0
    assert log_row["error_code"] == "UPSTREAM_CONNECT_FAILURE"
    assert "Authorization" not in log.read_text()
    assert "secret" not in log.read_text()
    diagnostics.record_failure(
        code="UPSTREAM_CONNECT_FAILURE", stage=2, model="mock",
        transport="https://example.com/v1/responses?key=secret",
        stage_elapsed_seconds=float("nan"))
    row2 = json.loads(log.read_text(encoding="utf-8").splitlines()[1])
    assert "transport_kind" not in row2
    assert "stage_elapsed_seconds" not in row2
    assert "secret" not in log.read_text()


def test_guided_partial_error_reports_safe_kind_without_changing_failure_status(monkeypatch):
    calls = [0]
    def fake_model(provider, prompt, content, *, timeout=360):
        calls[0] += 1
        if calls[0] == 1:
            return {"scene_tags": ["general"], "visible_objects": ["输送机"]}
        if calls[0] == 2:
            return {"observations": []}
        raise requests.exceptions.ConnectionError(ProtocolError(
            "Connection aborted.", RemoteDisconnected("Bearer PRIVATE KEY")))
    monkeypatch.setattr(inference, "_post_json", fake_model)
    photo = inference.PreparedPhoto(b"fake-image", "normalized", "raw", 100, 100)
    events = list(inference.run_demo(photo, provider={"model": "fake", "remote": False}))
    failures = [evt for evt in events if evt["event"] == "partial_error"]
    assert failures
    assert all(x["error_code"] == "UPSTREAM_CONNECT_FAILURE" for x in failures)
    assert all(x["transport_kind"] == "remote_closed" for x in failures)
    assert all(0 <= x["stage_elapsed_seconds"] <= 600 for x in failures)
    assert events[-1]["data"]["status"] == "PARTIAL_REVIEW_NEEDED"
    assert "PRIVATE KEY" not in json.dumps(events, ensure_ascii=False)
