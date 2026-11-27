"""Opt-in, bounded process-memory reuse of successfully validated stage outputs.

No task DB, no disk persistence, no raw photo/prompt/credential in a cache.
A resume is an explicit new request, not an automatic retry or billing guarantee.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import OrderedDict

TTL_SECONDS = 20 * 60
MAX_CHECKPOINTS = 4
MAX_STAGE_BYTES = 512 * 1024
MAX_CHECKPOINT_BYTES = 2 * 1024 * 1024
_SECRET = secrets.token_bytes(32)
_LOCK = threading.RLock()
_CACHE = OrderedDict()


def _encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def request_scope(photo, provider: dict, language: str, law_rag_enabled: bool) -> str:
    # HMAC (with per-process secret) binds resume to the actual credentials,
    # both image hashes and analysis configuration without storing them.
    scope = {
        "photo": photo.sha256,
        "original": photo.original_sha256,
        "provider": {key: provider.get(key) for key in (
            "endpoint", "model", "key", "api_type", "provider_mode",
            "proxy_mode", "stream_responses", "reasoning_effort", "remote")},
        "language": language,
        "law_rag_enabled": law_rag_enabled,
    }
    return hmac.new(_SECRET, _encode(scope), hashlib.sha256).hexdigest()


def stage_signature(prompt: str, content: list[dict], *, timeout: int,
                    stage: str, language: str) -> str:
    # Only the digest survives. Includes the exact prompt and RAG inputs.
    return hashlib.sha256(_encode([prompt, content, timeout, stage, language])).hexdigest()


class Checkpoint:
    def __init__(self, scope: str):
        self.token = secrets.token_urlsafe(32)
        self.scope = scope
        self.expires_at = time.monotonic() + TTL_SECONDS
        self.entries = {}
        self.reused = 0

    def begin(self):
        self.reused = 0
        self.expires_at = time.monotonic() + TTL_SECONDS

    def finish(self):
        self.expires_at = time.monotonic() + TTL_SECONDS

    def recall(self, label: str, signature: str):
        entry = self.entries.get(label)
        if not entry or not hmac.compare_digest(entry[0], signature):
            return None
        self.reused += 1
        return json.loads(entry[1])

    def remember(self, label: str, signature: str, validated: dict):
        """Remember validated success only, refusing oversized or invalid data."""
        try:
            payload = _encode(validated)
        except (TypeError, ValueError, OverflowError, RecursionError):
            return
        if len(payload) > MAX_STAGE_BYTES:
            return
        previous = self.entries.get(label)
        total = sum(len(entry[1]) for entry in self.entries.values())
        if previous:
            total -= len(previous[1])
        if total + len(payload) <= MAX_CHECKPOINT_BYTES:
            self.entries[label] = (signature, payload)

    def metadata(self) -> dict:
        return {
            "resume_token": self.token,
            "resume_ttl_seconds": TTL_SECONDS,
            "reused_stage_calls": self.reused,
            "cached_successful_calls": len(self.entries),
            "resume_requires_explicit_confirmation": True,
        }


def _prune():
    now = time.monotonic()
    for token in list(_CACHE):
        if _CACHE[token].expires_at < now:
            _CACHE.pop(token, None)


def create(scope: str) -> Checkpoint:
    with _LOCK:
        _prune()
        while len(_CACHE) >= MAX_CHECKPOINTS:
            _CACHE.popitem(last=False)
        cp = Checkpoint(scope)
        _CACHE[cp.token] = cp
        return cp


def resolve(token: str, scope: str) -> Checkpoint | None:
    with _LOCK:
        _prune()
        cp = _CACHE.get(token)
        if cp is None or not hmac.compare_digest(cp.scope, scope):
            return None
        _CACHE.move_to_end(token)
        cp.begin()
        return cp
