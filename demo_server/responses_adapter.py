"""OpenAI Responses-compatible adapter for the private default EHS API.
No photos, keys, or model responses are persisted here.
"""
from __future__ import annotations

from .upstream_retry import send_with_safe_retry

import json
import re
import requests

# Reasoning is fixed server-side; no browser setting can override this value.
FIXED_REASONING_EFFORT = 'max'
MAX_RESPONSE_TOKENS = 32768
STAGE_TOKEN_BUDGETS = {
    'scene': 4096,
    'open': 16384,
    'guided': 8192,
    'generic': MAX_RESPONSE_TOKENS,  # Legacy direct adapter callers.
}


def token_budget(*, stage: str, language: str) -> int:
    """Select explicit model stage budget regardless of prompt wording."""
    if language not in {'zh', 'en'}:
        raise ValueError('Unsupported response language')
    if stage not in STAGE_TOKEN_BUDGETS:
        raise ValueError('Unsupported model stage')
    return STAGE_TOKEN_BUDGETS[stage]


def _responses_text(body: dict) -> str:
    if body.get('status') in {'failed', 'cancelled', 'incomplete'}:
        raise ValueError('Responses API did not complete successfully')
    direct = body.get('output_text')
    if isinstance(direct, str) and direct.strip():
        return direct
    parts = []
    for entry in body.get('output', []):
        if not isinstance(entry, dict) or entry.get('type') != 'message':
            continue
        for item in entry.get('content', []):
            if isinstance(item, dict) and item.get('type') == 'output_text' and isinstance(item.get('text'), str):
                parts.append(item['text'])
    if not parts:
        raise ValueError('Responses API returned no output_text')
    return '\n'.join(parts)


def _stream_text(response) -> str:
    """Read SSE until explicit successful completion. Never replay after disconnect.

    A compatible gateway may ignore stream=True and return a single JSON body.
    That body is consumed from the same request; no paid fallback call.
    """
    content_type = getattr(response, 'headers', {}).get('Content-Type', '').lower()
    if 'text/event-stream' not in content_type:
        return _responses_text(response.json())
    data_lines = []
    data_bytes = 0
    total_bytes = 0
    event_name = ''
    done_parts = {}
    deltas = {}
    for line in response.iter_lines(chunk_size=256, decode_unicode=False):
        if isinstance(line, bytes):
            line = line.decode('utf-8')
        total_bytes += len(line.encode('utf-8')) + 1
        if total_bytes > 16 * 1024 * 1024:
            raise ValueError('Responses stream exceeds the safety limit')
        if line.startswith(':'):
            continue
        if line.startswith('event:'):
            event_name = line[6:].strip()
            continue
        if line.startswith('data:'):
            value = line[5:].lstrip(' ')
            data_bytes += len(value.encode('utf-8'))
            if data_bytes > 4 * 1024 * 1024:
                raise ValueError('Responses event exceeds the safety limit')
            data_lines.append(value)
            continue
        if line:
            continue
        if not data_lines:
            event_name = ''
            continue
        raw = '\n'.join(data_lines)
        data_lines = []
        data_bytes = 0
        event_hint, event_name = event_name, ''
        if raw.strip() == '[DONE]':
            break  # Not a successful Responses completion event by itself.
        event = json.loads(raw)
        if not isinstance(event, dict):
            raise ValueError('Invalid Responses stream event')
        kind = event.get('type', event_hint)
        if kind in {'error', 'response.failed', 'response.incomplete', 'response.cancelled'}:
            raise ValueError('Responses stream ended unsuccessfully')
        if kind in {'response.output_text.delta', 'response.output_text.done'}:
            oi, ci = event.get('output_index', 0), event.get('content_index', 0)
            if type(oi) is not int or type(ci) is not int or not (0 <= oi < 128 and 0 <= ci < 128):
                raise ValueError('Invalid streamed output index')
            key = (oi, ci)
            if kind.endswith('.delta'):
                delta = event.get('delta')
                if not isinstance(delta, str):
                    raise ValueError('Invalid streamed text delta')
                deltas.setdefault(key, []).append(delta)
            else:
                value = event.get('text')
                if not isinstance(value, str):
                    raise ValueError('Invalid streamed text completion')
                if key in deltas and ''.join(deltas[key]) != value:
                    raise ValueError('Streamed text completion mismatch')
                done_parts[key] = value
        if kind == 'response.completed':
            body = event.get('response')
            if not isinstance(body, dict) or body.get('status') != 'completed':
                raise ValueError('Missing successful final Responses status')
            try:
                return _responses_text(body)
            except ValueError:
                # Some compatible gateways omit output from the completion object.
                # Accept only explicitly completed text parts, not unfinished deltas.
                if done_parts and set(deltas) <= set(done_parts):
                    text = '\n'.join(done_parts[k] for k in sorted(done_parts))
                    if text.strip():
                        return text
                raise
    raise requests.exceptions.ConnectionError('Responses stream ended before response.completed')


def _consume_response(resp, streaming: bool) -> str:
    try:
        if 300 <= resp.status_code < 400:
            raise ValueError('Provider redirect refused')
        resp.raise_for_status()
        return _stream_text(resp) if streaming else _responses_text(resp.json())
    finally:
        close = getattr(resp, 'close', None)
        if callable(close):
            close()


def post_responses(provider: dict, system_prompt: str, content: list[dict], *,
                   timeout: int = 180, stage: str = 'generic',
                   language: str = 'zh') -> dict:
    items = []
    for item in content:
        if item.get('type') == 'text':
            items.append({'type': 'input_text', 'text': str(item.get('text', ''))})
        elif item.get('type') == 'image_url':
            url = item.get('image_url', {}).get('url', '')
            if not isinstance(url, str) or not url.startswith('data:image/jpeg;base64,'):
                raise ValueError('Expected a sanitized in-memory JPEG data URL')
            items.append({'type': 'input_image', 'image_url': url})
        else:
            raise ValueError('Unsupported input type')
    # Stable stage/language identifiers, never prompt text prefixes.
    # MAX reasoning is unchanged; language affects validation, not numeric caps.
    max_tokens = token_budget(stage=stage, language=language)
    payload = {
        'model': provider['model'],
        'instructions': system_prompt + '\nReturn only a valid JSON object. Do not use markdown fences.',
        'input': [{'role': 'user', 'content': items}],
        'max_output_tokens': max_tokens,
        'reasoning': {'effort': FIXED_REASONING_EFFORT},
    }
    streaming = provider.get('stream_responses', True)
    if streaming:
        payload['stream'] = True
    headers = {'Authorization': 'Bearer ' + provider['key'], 'Content-Type': 'application/json'}
    if streaming:
        headers['Accept'] = 'text/event-stream, application/json'
    if provider.get('proxy_mode') == 'direct':
        with requests.Session() as session:
            session.trust_env = False  # Ignore Windows registry system proxy for this API only.
            resp = send_with_safe_retry(lambda: session.post(
                provider['endpoint'], json=payload, headers=headers,
                timeout=(15, timeout), allow_redirects=False, stream=streaming))
            raw = _consume_response(resp, streaming).strip()
    else:
        resp = send_with_safe_retry(lambda: requests.post(
            provider['endpoint'], json=payload, headers=headers,
            timeout=(15, timeout), allow_redirects=False, stream=streaming))
        raw = _consume_response(resp, streaming).strip()
    raw = re.sub(r'<think>.*?</think>\s*', '', raw, flags=re.S | re.I)
    if raw.startswith('```'):
        raw = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw, flags=re.I).strip()
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError('Model must return a JSON object')
    return obj
