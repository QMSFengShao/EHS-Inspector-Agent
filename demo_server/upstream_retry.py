"""Bounded fail-safe upstream retries for the lightweight demo (no queues).

Only retry before an HTTP request was established, or after an explicit
HTTP 429 refusal. Read timeouts, ambiguous disconnects, HTTP 5xx and
all protocol/JSON errors are NEVER auto-replayed: billing may have occurred.
"""
from __future__ import annotations

import time
from collections.abc import Callable

import requests

try:
    from urllib3.exceptions import NewConnectionError, NameResolutionError
except ImportError:  # Compatibility with older urllib3 releases.
    from urllib3.exceptions import NewConnectionError
    NameResolutionError = NewConnectionError


def _unambiguously_preconnect(exc: Exception) -> bool:
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return True
    if isinstance(exc, (requests.exceptions.SSLError,
                        requests.exceptions.ReadTimeout)):
        return False
    if not isinstance(exc, requests.exceptions.ConnectionError):
        return False
    # Do not use ambiguous string matching: "remote end closed" / EOF
    # might mean the upstream has already accepted and billed the request.
    seen: set[int] = set()
    pending: list[object] = [exc]
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, (NewConnectionError, NameResolutionError)):
            return True
        if isinstance(item, BaseException):
            pending.extend(x for x in item.args if isinstance(x, BaseException))
            if item.__cause__ is not None:
                pending.append(item.__cause__)
            if item.__context__ is not None:
                pending.append(item.__context__)
            reason = getattr(item, "reason", None)
            if isinstance(reason, BaseException):
                pending.append(reason)
    return False


def _retry_after(response: requests.Response) -> float | None:
    value = response.headers.get("Retry-After", "").strip()
    if not value:
        return 0.3
    # Do not park this demo worker on long Retry-After windows.
    # HTTP-date formatted values are deliberately not parsed or replayed.
    try:
        seconds = float(value)
    except ValueError:
        return None
    if not 0 <= seconds <= 2:
        return None
    return max(0.3, seconds)


def send_with_safe_retry(send: Callable[[], requests.Response],
                         *, sleep: Callable[[float], None] | None = None
                         ) -> requests.Response:
    """At most two sends. Only one safe retry; all other cases propagate."""
    sleeper = sleep if sleep is not None else time.sleep
    for attempt in range(2):
        try:
            response = send()
        except requests.exceptions.RequestException as exc:
            if attempt == 0 and _unambiguously_preconnect(exc):
                sleeper(0.3)
                continue
            raise
        if response.status_code == 429 and attempt == 0:
            delay = _retry_after(response)
            if delay is not None:
                response.close()
                sleeper(delay)
                continue
        return response
    raise RuntimeError("Unreachable retry state")
