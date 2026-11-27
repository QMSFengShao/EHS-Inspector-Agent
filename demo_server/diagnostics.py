"""Sanitized operator diagnostics: never persist raw photos, prompts, API keys, or provider bodies."""
from __future__ import annotations

import json
import threading
import math
from http.client import RemoteDisconnected
from urllib3.exceptions import NewConnectionError, NameResolutionError
from datetime import datetime, timezone
from pathlib import Path

import requests

_LOG_LOCK = threading.Lock()
_LOG_DIR = Path(__file__).resolve().parent.parent / 'logs'
_LOG_FILE = _LOG_DIR / 'ehs_errors.jsonl'


_TRANSPORT_KINDS = frozenset({
    'connect_timeout', 'read_timeout', 'tls_failure', 'name_resolution_failure',
    'connection_refused', 'remote_closed', 'connection_reset',
    'preconnect_failure', 'connection_error_unspecified', 'not_transport',
})


def transport_kind(exc: Exception) -> str:
    """Sanitized error category only. Never use raw exception messages or URLs."""
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return 'connect_timeout'
    if isinstance(exc, requests.exceptions.ReadTimeout):
        return 'read_timeout'
    if isinstance(exc, requests.exceptions.SSLError):
        return 'tls_failure'
    if not isinstance(exc, requests.exceptions.ConnectionError):
        return 'not_transport'
    seen = set()
    queue = [exc]
    kinds = set()
    for _ in range(24):
        if not queue:
            break
        current = queue.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, NameResolutionError):
            kinds.add('name_resolution_failure')
        elif isinstance(current, ConnectionRefusedError):
            kinds.add('connection_refused')
        elif isinstance(current, RemoteDisconnected):
            kinds.add('remote_closed')
        elif isinstance(current, ConnectionResetError):
            kinds.add('connection_reset')
        elif isinstance(current, NewConnectionError):
            kinds.add('preconnect_failure')
        # Do not inspect string error messages; may embed private API paths.
        if isinstance(current, BaseException):
            queue.extend(x for x in current.args if isinstance(x, BaseException))
            for child in (current.__cause__, current.__context__, getattr(current, 'reason', None)):
                if isinstance(child, BaseException):
                    queue.append(child)
    for candidate in ('name_resolution_failure', 'connection_refused',
                      'connection_reset', 'remote_closed', 'preconnect_failure'):
        if candidate in kinds:
            return candidate
    return 'connection_error_unspecified'


def classify_error(exc: Exception) -> dict:
    status = getattr(getattr(exc, 'response', None), 'status_code', None)
    if isinstance(exc, requests.exceptions.SSLError):
        code = 'TLS_CONNECTION_FAILURE'
        message = '到模型服务的 TLS/SSL 连接失败，请检查代理、证书和网络稳定性。'
    elif isinstance(exc, requests.exceptions.Timeout):
        code = 'MODEL_TIMEOUT'
        message = '模型服务响应超时，MAX 推理可能需要较长时间。'
    elif isinstance(exc, requests.exceptions.HTTPError):
        code = 'UPSTREAM_HTTP_' + str(status or 'UNKNOWN')
        if status in (401, 403):
            message = '模型服务拒绝认证，请核对 API Key 与账户权限。'
        elif status == 402:
            message = '模型服务提示计费或余额问题，请查看服务商账户。'
        elif status == 429:
            message = '模型服务限流，请稍后再试或降低并发。'
        elif status in (400, 422):
            message = '模型服务拒绝当前请求参数或格式，请核对模型及 Responses API 兼容性。'
        elif status in (502, 504, 524):
            message = '上游模型网关超时或连接失败；MAX 推理可能超出单次网关时限，建议减少每轮检查项。'
        elif status and status >= 500:
            message = '模型服务端返回错误。'
        else:
            message = '模型服务拒绝请求。'
    elif isinstance(exc, requests.exceptions.ConnectionError):
        code = 'UPSTREAM_CONNECT_FAILURE'
        message = '连接模型服务时发生中断；可能是上游网关超时或连接重置，也可能与本机网络有关。仅凭此代码无法判定故障方。'
    elif isinstance(exc, json.JSONDecodeError):
        code = 'MODEL_INVALID_JSON'
        message = '模型输出未能解析为 JSON，无法生成可靠检查结果。'
    elif isinstance(exc, (KeyError, TypeError, IndexError)):
        code = 'MODEL_RESPONSE_SCHEMA_ERROR'
        message = '模型输出与检查数据格式不兼容。'
    elif isinstance(exc, ValueError):
        code = 'MODEL_RESPONSE_VALIDATION_FAILURE'
        message = '模型输出未通过结构化验证；已拒绝生成虚假的检查结果。'
    else:
        code = 'INTERNAL_ANALYSIS_FAILURE'
        message = '分析过程中发生内部错误。'
    return {'error_code': code, 'upstream_http_status': status, 'message': message}


def record_failure(*, code: str, stage: int, model: str,
                   http_status: int | None = None,
                   transport: str | None = None,
                   stage_elapsed_seconds: float | None = None) -> None:
    """Limited metadata-only audit log; never pass exception text or credentials."""
    entry = {'time_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
             'error_code': code, 'stage': stage,
             'model': model[:120], 'upstream_http_status': http_status}
    if transport in _TRANSPORT_KINDS:
        entry['transport_kind'] = transport
    if (isinstance(stage_elapsed_seconds, (int, float))
            and not isinstance(stage_elapsed_seconds, bool)
            and math.isfinite(stage_elapsed_seconds)):
        entry['stage_elapsed_seconds'] = round(max(0, min(3600, stage_elapsed_seconds)), 2)
    try:
        with _LOG_LOCK:
            _LOG_DIR.mkdir(parents=True, exist_ok=True)
            # Bound history to avoid indefinite log growth.
            if _LOG_FILE.exists() and _LOG_FILE.stat().st_size > 400_000:
                lines = _LOG_FILE.read_text(encoding='utf-8').splitlines()[-200:]
                _LOG_FILE.write_text('\n'.join(lines)+'\n', encoding='utf-8')
            with _LOG_FILE.open('a', encoding='utf-8') as f:
                f.write(json.dumps(entry, ensure_ascii=False)+'\n')
    except OSError:
        pass
