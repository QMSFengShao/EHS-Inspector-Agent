"""Small, versioned, local checklist retrieval; this is NOT authoritative law RAG.

Rules guide what to inspect, not what to conclude. No clause numbers live here.
"""
from __future__ import annotations
import json
from pathlib import Path

SCENES = frozenset({'general', 'egress', 'machinery', 'electrical', 'height',
                    'fire', 'storage', 'vehicle', 'pressure'})
DEFAULT_CATALOG = Path(__file__).parent / 'data' / 'checks.json'
OBJECT_HINTS = {
    'machinery': ('conveyor', 'roller', 'shaft', 'crusher', 'machine', 'belt',
                  '\u8f93\u9001\u673a', '\u7834\u788e\u673a', '\u76ae\u5e26'),
    'electrical': ('transformer', 'electric', 'electrical', 'cabinet', 'switchboard',
                   '\u53d8\u538b\u5668', '\u914d\u7535', '\u7535\u67dc', '\u7535\u7ebf'),
    'egress': ('door', 'exit', 'corridor', 'passage', 'walkway', '\u95e8', '\u901a\u9053'),
    'height': ('stairs', 'ladder', 'platform', 'handrail', 'guardrail',
               '\u697c\u68af', '\u5e73\u53f0', '\u680f\u6746'),
    'fire': ('extinguisher', 'hydrant', 'fire', '\u6d88\u9632'),
    'storage': ('stack', 'pallet', 'warehouse', 'stockpile', '\u8d27\u67b6', '\u5806\u6599'),
    'vehicle': ('forklift', 'truck', 'loader', '\u53c9\u8f66'),
    'pressure': ('compressor', 'air tank', 'gas cylinder', '\u50a8\u7f50'),
}


def load_checks(path: str | Path | None = None) -> list[dict]:
    data = json.loads(Path(path or DEFAULT_CATALOG).read_text(encoding='utf-8'))
    if data.get('kind') != 'inspection_questions_not_legal_conclusions':
        raise ValueError('Checklist requires explicit nonlegal provenance')
    checks = data.get('checks')
    if not isinstance(checks, list) or not checks:
        raise ValueError('Checklist must have nonempty checks')
    keys = set()
    for c in checks:
        if not isinstance(c, dict) or not {'id', 'scenes', 'question'} <= c.keys():
            raise ValueError('Malformed checklist entry')
        if not c['id'] or c['id'] in keys or not c['question']:
            raise ValueError('Duplicate or blank checklist entry')
        keys.add(c['id'])
        if not isinstance(c['scenes'], list) or not set(c['scenes']) <= SCENES:
            raise ValueError(f'Unexpected scene in checklist: {c["id"]}')
        if not str(c['question']).strip():
            raise ValueError('Blank question')
    return checks


def retrieve_checks(scene_tags: list[str], visible_objects: list[str] | None = None,
                    *, path: str | Path | None = None, limit: int = 14) -> list[dict]:
    """Deterministic high-recall retrieval. General checks ALWAYS apply.

    This is a structural retrieval baseline; vector/keyword RAG can be added later.
    """
    if limit < 4:
        raise ValueError('At least four general checks must be allowed')
    tags = set(scene_tags) & SCENES
    # A second retrieval path recognizes objects even if scene tags are omitted.
    # Object words select QUESTIONS only; they do not assert risk or compliance.
    words = ' '.join(visible_objects or []).lower()
    for scene, hints in OBJECT_HINTS.items():
        if any(hint.lower() in words for hint in hints):
            tags.add(scene)
    if 'egress' in tags:
        tags.add('general')
    checks = load_checks(path)
    generic = [c for c in checks if 'general' in c['scenes']]
    specific = [c for c in checks if 'general' not in c['scenes'] and tags.intersection(c['scenes'])]
    return (generic + specific)[:limit]
