"""Optional vision adapter. No network calls occur unless a provider is configured explicitly."""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import requests

from .core import load_manifest, log_event, save_manifest, utcnow


SYSTEM = '''你是工贸企业现场安全检查中的视觉证据提取助手，不是执法人员或最终签字专家。
仅描述照片直接可见的事实，并提出可供人工验证的危险源或事故隐患候选。
必须明确区分：①可观察事实；②可能的事故风险；③仅靠照片无法确认的事实。
禁止把预检查报告的断言当成照片事实。不要推断测量值、设备内部状态、证照、事故等级、法规具体条文。
不得给出“符合”或“不符合”的最终结论。引用法规由独立法规匹配模块完成。
只输出 JSON 对象，字段为 observations（数组），每个元素必须包含：
photo_id（必须来自输入提供的 ID）, visible_fact, risk_candidate, uncertainty, on_site_checks。
没有可靠可见证据时输出 observations: []，不要为了完成任务而猜测。'''


def _sanitize_output(payload: dict, allowed_photo_ids: set[str]) -> list[dict]:
    observations = payload.get('observations')
    if not isinstance(observations, list):
        raise ValueError('Model output lacks observations array')
    accepted = []
    for obs in observations:
        if not isinstance(obs, dict):
            raise ValueError('observation is not an object')
        needed = ('photo_id', 'visible_fact', 'risk_candidate', 'uncertainty', 'on_site_checks')
        if any(key not in obs for key in needed):
            raise ValueError('observation has missing keys')
        if str(obs['photo_id']) not in allowed_photo_ids:
            raise ValueError('Model invented an unsupported photo_id')
        if not str(obs['visible_fact']).strip():
            raise ValueError('visible_fact cannot be empty')
        clean = {key: obs[key] for key in needed}
        if isinstance(clean['on_site_checks'], str):
            clean['on_site_checks'] = [clean['on_site_checks']]
        if not isinstance(clean['on_site_checks'], list):
            raise ValueError('on_site_checks must be a list')
        accepted.append(clean)
    return accepted


def analyze_vision(workspace_path: str, *, base_url: str = '', api_key: str = '', model: str = '',
                   allow_remote: bool = False, timeout_seconds: int = 90) -> dict:
    workspace = Path(workspace_path).expanduser().resolve()
    manifest = load_manifest(workspace)
    endpoint = (base_url or os.environ.get('EHS_VISION_BASE_URL') or '').rstrip('/')
    token = api_key or os.environ.get('EHS_VISION_API_KEY') or ''
    model_name = model or os.environ.get('EHS_VISION_MODEL') or ''
    if not endpoint or not model_name:
        raise ValueError('Set EHS_VISION_BASE_URL and EHS_VISION_MODEL explicitly to enable inference')
    parsed = urlparse(endpoint)
    local = parsed.hostname in {'localhost', '127.0.0.1', '::1'}
    if parsed.scheme not in {'https', 'http'} or (not local and parsed.scheme != 'https'):
        raise ValueError('Non-local vision endpoints must use HTTPS')
    if not local and not allow_remote:
        raise PermissionError('Remote image transmission requires --allow-remote and customer authorization')
    if not local and not token:
        raise ValueError('Remote endpoint requires EHS_VISION_API_KEY')
    if not endpoint.endswith('/chat/completions'):
        endpoint = endpoint + '/chat/completions'
    count = 0
    failures = []
    for item in manifest['items']:
        evidence = item['evidence']
        if not evidence:
            item['vision'] = {'status': 'NO_IMAGE', 'observations': []}
            continue
        content = [{'type': 'text', 'text': json.dumps({
            'item_id': item['item_id'], 'check_requirement': item['requirement'],
            'source_reference_unverified': item['source_reference_unverified'],
            'photos': [e['evidence_id'] for e in evidence]
        }, ensure_ascii=False)}]
        try:
            for e in evidence:
                image = (workspace / e['file']).resolve()
                if not image.is_relative_to(workspace) or not image.is_file():
                    raise ValueError('Image path escapes workspace or file not found')
                data_url = f'data:{e["mime"]};base64,{base64.b64encode(image.read_bytes()).decode("ascii")}'
                content.append({'type': 'text', 'text': f'photo_id={e["evidence_id"]}'})
                content.append({'type': 'image_url', 'image_url': {'url': data_url}})
            response = requests.post(endpoint, timeout=timeout_seconds,
                headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
                json={'model': model_name, 'temperature': 0, 'messages': [
                    {'role': 'system', 'content': SYSTEM},
                    {'role': 'user', 'content': content}]})
            response.raise_for_status()
            text = response.json()['choices'][0]['message']['content']
            if not isinstance(text, str):
                raise ValueError('Non-text model output')
            raw = text.strip()
            if raw.startswith('```'):
                raw = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw, flags=re.I).strip()
            observations = _sanitize_output(json.loads(raw), {e['evidence_id'] for e in evidence})
            item['vision'] = {'status': 'CANDIDATES_ONLY', 'model': model_name,
                              'analyzed_at': utcnow(), 'observations': observations}
            count += 1
            log_event(workspace, 'vision_candidates', {'item_id': item['item_id'],
                                                       'model': model_name, 'count': len(observations)})
        except Exception as exc:
            msg = f'{type(exc).__name__}: {exc}'
            item['vision'] = {'status': 'ERROR_REQUIRES_REVIEW', 'observations': [], 'error': msg}
            failures.append({'item_id': item['item_id'], 'error': msg[:400]})
            log_event(workspace, 'vision_error', {'item_id': item['item_id'], 'error': msg[:400]})
        # Persist each item, so API failures do not erase completed analysis.
        save_manifest(workspace, manifest)
    return {'analyzed_items': count, 'failed': failures, 'total_evidence_items': sum(bool(x['evidence']) for x in manifest['items'])}
