"""Conservative, locally curated legal citation matching. No invented clauses."""
from __future__ import annotations
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from .core import load_manifest, log_event, save_manifest


def normalize(value: str) -> str:
    return re.sub(r'\s+', '', value.upper().replace('—', '-').replace('－','-').replace('–','-'))


def verify_law_catalog(workspace_path: str, catalog_path: str, inspection_date: str) -> dict:
    workspace = Path(workspace_path).expanduser().resolve()
    manifest = load_manifest(workspace)
    date.fromisoformat(inspection_date)  # validates ISO YYYY-MM-DD
    catalog = json.loads(Path(catalog_path).read_text(encoding='utf-8'))
    if not isinstance(catalog.get('clauses', []), list):
        raise ValueError('Catalog must include a clauses array')
    usable = []
    for clause in catalog.get('clauses', []):
        needed = ('key', 'standard_code', 'clause', 'exact_text', 'official_url',
                  'valid_from', 'verified_by', 'verified_on')
        if any(not clause.get(k) for k in needed):
            continue
        parsed = urlparse(clause['official_url'])
        if parsed.scheme != 'https' or not parsed.hostname:
            continue
        if clause['valid_from'] > inspection_date:
            continue
        if clause.get('valid_to') and clause['valid_to'] < inspection_date:
            continue
        if clause['verified_on'] > inspection_date:
            # A future check cannot prove the earlier inspection actually used a verified source.
            continue
        usable.append(clause)
    counts = {'matched_items': 0, 'unmatched_items': 0, 'available_catalog_clauses': len(usable)}
    for item in manifest['items']:
        raw = normalize(item['source_reference_unverified'])
        matches = []
        for c in usable:
            if normalize(c['standard_code']) not in raw:
                continue
            # Require exact article/section identifier in source text to avoid wrong clause.
            # Never treat an old-number reference as a match for a revised standard.
            if normalize(c['clause']) not in raw:
                continue
            matches.append(c['key'])
        item['legal_validation'] = {
            'status': 'CURATED_MATCH_REQUIRES_APPLICABILITY_REVIEW' if matches else 'UNVERIFIED_SOURCE_TEXT',
            'verified_clause_keys': matches,
            'inspection_date': inspection_date,
            'note': 'Catalog links and validity dates were human-entered; site-wide updates and applicability still require reviewer check.'
        }
        counts['matched_items' if matches else 'unmatched_items'] += 1
    save_manifest(workspace, manifest)
    log_event(workspace, 'law_catalog_match', {'catalog': str(Path(catalog_path).resolve()), **counts})
    return counts
