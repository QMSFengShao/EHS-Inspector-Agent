"""Admin-configured API-first providers and vetted ephemeral visitor BYOK providers.

Never accept an arbitrary user-supplied URL: each visitor endpoint is chosen from an
operator-controlled allowlist. No API keys are persisted or returned in status JSON.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
from urllib.parse import urlsplit

from ehs_harness.agent import _provider


PROVIDER_PRESETS: dict[str, dict[str, str]] = {
    'bailian-cn': {'label': '阿里云百炼 · 北京', 'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'hint': '例如 qwen3.7-plus（需开通对应模型）'},
    'bailian-sg': {'label': '阿里云百炼 · 新加坡', 'base_url': 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1', 'hint': '填写你账户支持的视觉模型 ID'},
    'siliconflow': {'label': '硅基流动 SiliconFlow', 'base_url': 'https://api.siliconflow.cn/v1', 'hint': '填写服务商控制台中的视觉模型完整 ID'},
    'openrouter': {'label': 'OpenRouter', 'base_url': 'https://openrouter.ai/api/v1', 'hint': '例如 provider/model-name（必须支持图像）'},
    'openai': {'label': 'OpenAI API', 'base_url': 'https://api.openai.com/v1', 'hint': '填写支持图像输入的模型 ID'},
}


def _safe_base_url(raw: str) -> str:
    """HTTPS-only, public DNS host, no parameters or endpoint suffix.

    For extra providers, the admin is responsible for approving the service's
    data handling. Visitor-supplied IPs, URLs and hostnames are NEVER accepted.
    """
    url = raw.strip().rstrip('/')
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('访客 API 的预设地址必须是独立的 HTTPS 域名')
    if parsed.query or parsed.fragment or parsed.port not in (None, 443):
        raise ValueError('服务商地址不得含 URL 参数、非标准端口或身份信息')
    host = parsed.hostname
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError('访客服务商地址不允许使用 IP 字面量')
    if ('.' not in host or host.endswith('.local') or host.endswith('.localhost')
            or host in {'localhost', 'metadata.google.internal'}
            or not re.fullmatch(r'[a-z0-9.-]{4,253}', host)):
        raise ValueError('访客服务商必须是可信公网 DNS 域名')
    if url.endswith('/chat/completions'):
        raise ValueError('请填写 API Base URL，不要填写完整 chat/completions 路径')
    if len(url) > 300:
        raise ValueError('API 地址过长')
    return url


def visitor_catalog() -> dict[str, dict[str, str]]:
    catalog = {key: dict(value) for key, value in PROVIDER_PRESETS.items()}
    # Optional extras are added ONLY by the operator at server startup.
    raw = os.getenv('EHS_BYOK_EXTRA_PROVIDERS_JSON', '').strip()
    if raw:
        additions = json.loads(raw)
        if not isinstance(additions, list) or len(additions) > 15:
            raise ValueError('EHS_BYOK_EXTRA_PROVIDERS_JSON 必须是最多 15 个服务商的数组')
        for entry in additions:
            if not isinstance(entry, dict):
                raise ValueError('服务商配置必须是对象')
            id_ = str(entry.get('id', ''))
            label = str(entry.get('label', ''))
            if not re.fullmatch(r'[a-z][a-z0-9_-]{1,39}', id_) or id_ in catalog:
                raise ValueError('额外服务商 ID 无效或重复')
            if not 1 <= len(label) <= 80:
                raise ValueError('额外服务商名称无效')
            catalog[id_] = {'label': label,
                            'base_url': _safe_base_url(str(entry.get('base_url', ''))),
                            'hint': str(entry.get('hint', '填写视觉模型 ID'))[:120]}
    # Validate the built-in catalog, too, in case it was modified in the future.
    for value in catalog.values():
        _safe_base_url(value['base_url'])
    return catalog


def public_visitor_catalog() -> list[dict[str, str]]:
    return [{'id': id_, 'label': x['label'], 'hint': x['hint']}
            for id_, x in visitor_catalog().items()]


def default_model_choices() -> list[str]:
    """Only the operator decides which models may spend the demo site's API credits."""
    configured = os.getenv('EHS_VISION_MODEL', '').strip()
    raw = os.getenv('EHS_DEFAULT_MODELS', '').strip()
    if not raw:
        return [configured] if configured else []
    models = [name.strip() for name in raw.split(',')]
    if not 1 <= len(models) <= 12 or any(
        not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{1,99}', m) for m in models
    ) or len(set(models)) != len(models):
        raise ValueError('EHS_DEFAULT_MODELS has invalid or duplicate model IDs')
    if configured and configured not in models:
        raise ValueError('EHS_VISION_MODEL must be among EHS_DEFAULT_MODELS')
    return models


def default_provider(model_override: str | None = None) -> dict:
    """Default API is configured by the operator; blank = not configured.

    No Ollama, tiny model, or placeholder secret is silently selected.
    """
    base_url = os.getenv('EHS_VISION_BASE_URL', '').strip()
    model = (model_override or os.getenv('EHS_VISION_MODEL', '')).strip()
    if model_override is not None and model_override not in default_model_choices():
        raise ValueError('The selected model is not in the operator allowlist')
    key = os.getenv('EHS_VISION_API_KEY', '').strip()
    allow_remote = os.getenv('EHS_ALLOW_REMOTE', '').lower().strip() in {'true', 'yes', '1'}
    if not base_url or not model:
        raise ValueError('服务器尚未配置默认视觉模型；请设置 EHS_VISION_BASE_URL 和 EHS_VISION_MODEL')
    if key.startswith(('REPLACE_WITH_', 'YOUR_REAL_', 'YOUR_PRIVATE_', 'sk-REPLACE_')):
        raise ValueError('默认 API Key 仍为模板占位符')
    selected = _provider(base_url, model, key, allow_remote)
    api_type = os.getenv('EHS_VISION_API_TYPE', 'chat').strip().lower()
    if api_type not in {'chat', 'responses'}:
        raise ValueError('EHS_VISION_API_TYPE must be chat or responses')
    if api_type == 'responses':
        selected['endpoint'] = base_url.rstrip('/') + '/responses'
    selected['api_type'] = api_type
    if api_type == 'responses':
        stream_option = os.getenv('EHS_RESPONSES_STREAM', '1').strip().lower()
        if stream_option not in {'1', '0', 'true', 'false', 'yes', 'no'}:
            raise ValueError('EHS_RESPONSES_STREAM must be true or false')
        selected['stream_responses'] = stream_option in {'1', 'true', 'yes'}
    proxy_mode = os.getenv('EHS_VISION_PROXY_MODE', 'system').strip().lower()
    if proxy_mode not in {'system', 'direct'}:
        raise ValueError('EHS_VISION_PROXY_MODE must be system or direct')
    selected['proxy_mode'] = proxy_mode
    selected['reasoning_effort'] = 'max' if api_type == 'responses' else 'provider_default'
    return {**selected, 'provider_mode': 'default', 'provider_label': '演示站默认 API'}


def default_status() -> dict:
    """Only report configuration presence, not an unverified upstream health check."""
    data = {'model': '未配置', 'remote': True, 'ready': False,
            'message': '尚未配置服务器默认视觉 API', 'verification': 'NOT_TESTED'}
    try:
        p = default_provider()
        data.update(model=p['model'], remote=p['remote'], ready=True,
                    message='服务器默认 API 已配置；实际连接将在首次分析时验证')
    except (PermissionError, ValueError) as exc:
        if os.getenv('EHS_VISION_MODEL'):
            data['model'] = os.getenv('EHS_VISION_MODEL', '')[:160]
        data['message'] = '默认 API 配置不完整或尚未授权远程调用'
    return data


def visitor_provider(provider_id: str, model: str, api_key: str) -> dict:
    catalog = visitor_catalog()
    if provider_id not in catalog:
        raise ValueError('不支持该 API 服务商，管理员可将其加入服务端白名单')
    model = (model or '').strip()
    api_key = (api_key or '').strip()
    if not re.fullmatch(r'[\w./:+-]{1,160}', model, re.UNICODE):
        raise ValueError('模型名为空或格式无效')
    if not (8 <= len(api_key) <= 512) or any(c in api_key for c in '\r\n\x00'):
        raise ValueError('API Key 未填写或格式无效')
    spec = catalog[provider_id]
    return {**_provider(spec['base_url'], model, api_key, True),
            'provider_mode': 'visitor', 'provider_label': spec['label']}
