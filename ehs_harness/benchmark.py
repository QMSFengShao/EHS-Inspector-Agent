"""Legacy three-column risk register as a *blind* image-only benchmark.

The source's historical assertions are kept exclusively in the separate answer key.
The vision model sees only a neutral inspection prompt and image bytes; it is not
shown labels, source references, conclusions, or the chapter's narrative.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from docx import Document

from .core import (_read_row_images, log_event, save_manifest,
                   sha256_file, utcnow, load_manifest)


def _norm(txt: str) -> str:
    return ''.join(txt.split())


def _find_legacy_table(document: Any) -> tuple[int, Any]:
    candidates = []
    for idx, tbl in enumerate(document.tables):
        if len(tbl.rows) < 2 or len(tbl.columns) != 3:
            continue
        head = [_norm(c.text) for c in tbl.rows[0].cells]
        if '序号' in head[0] and '隐患' in head[1] and '照片' in head[2]:
            candidates.append((idx, tbl))
    if len(candidates) != 1:
        raise ValueError(f'Expected one 3-column legacy risk table, found {len(candidates)}')
    return candidates[0]


def prepare_legacy_benchmark(docx_path: str, workspace_path: str, answers_path: str) -> dict:
    source = Path(docx_path).expanduser().resolve()
    workspace = Path(workspace_path).expanduser().resolve()
    answers = Path(answers_path).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != '.docx':
        raise ValueError('Input must be an existing .docx')
    if answers.is_relative_to(workspace):
        raise ValueError('Answer key must be stored OUTSIDE the vision workspace')
    if (workspace / 'manifest.json').exists() or answers.exists():
        raise FileExistsError('Do not overwrite an existing run or answer key')
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / 'evidence').mkdir(exist_ok=True)
    answers.parent.mkdir(parents=True, exist_ok=True)
    document = Document(source)
    table_index, table = _find_legacy_table(document)
    items = []
    gold = []
    for row_index, row in enumerate(table.rows[1:], start=1):
        seq = _norm(row.cells[0].text)
        if not seq.isdigit():
            raise ValueError(f'Unexpected sequence at row {row_index}: {seq!r}')
        item_id = f'legacy-t{table_index:02d}-r{row_index:03d}'
        evidence = _read_row_images(row.cells[2], document, workspace / 'evidence', item_id)
        # IMPORTANT: NEVER transmit the historical answer with model input.
        items.append({
            'item_id': item_id, 'table_index': table_index,
            'row_index': row_index, 'sequence': seq,
            'requirement': '只根据照片描述直接可见的设备、设施与危险线索；禁止推断照片未覆盖区域。',
            'source_reference_unverified': '', 'precheck_record_unverified': '',
            'original_conclusion_text': '', 'evidence': evidence,
            'vision': {'status': 'NOT_RUN' if evidence else 'NO_IMAGE', 'observations': []},
            'legal_validation': {'status': 'UNVERIFIED_SOURCE_TEXT', 'verified_clause_keys': []},
            'human_review': {'decision': '待核实', 'reviewer': '', 'reviewed_at': '', 'notes': '', 'override_reason': ''},
            '_columns': {'decision': -1, 'notes': -1}
        })
        gold.append({'item_id': item_id, 'sequence': seq,
                     'historical_source_assertion_unverified': row.cells[1].text.strip(),
                     'source_table_row': row_index,
                     'source_photo_count': len(evidence),
                     'evidence_hashes': [e['sha256'] for e in evidence]})
    if not items:
        raise ValueError('Legacy risk register is empty')
    manifest = {
        'schema_version': 1, 'harness_version': '0.2.0', 'mode': 'legacy_benchmark',
        'created_at': utcnow(), 'source_docx': str(source),
        'source_sha256': sha256_file(source),
        'tables': [{'table_index': table_index, 'rows': len(table.rows),
                    'evidence_column': 2, 'decision_column': -1}],
        'items': items,
        'policy': {'automatic_conclusion_permitted': False,
                   'photo_alone_is_never_proof_of_compliance': True,
                   'reference_answer_not_model_input': True,
                   'benchmark_output_must_never_be_exported_as_final_findings': True}
    }
    save_manifest(workspace, manifest)
    answer_key = {
        'source_sha256': manifest['source_sha256'],
        'purpose': 'historical reference only, not verified ground truth',
        'strictly_not_for_vision_input': True,
        'source_document': source.name, 'rows': gold
    }
    answers.write_text(json.dumps(answer_key, ensure_ascii=False, indent=2), encoding='utf8')
    review_template = {'source_sha256': manifest['source_sha256'], 'decisions': [
        {'item_id': i['item_id'], 'source_photo_count': len(i['evidence']),
         'human_eval_of_model': '未审', 'model_candidates': [], 'reviewer_notes': ''}
        for i in items
    ]}
    (workspace / 'benchmark_review_template.json').write_text(json.dumps(review_template, ensure_ascii=False, indent=2), encoding='utf8')
    log_event(workspace, 'benchmark_prepare', {
        'source_sha256': manifest['source_sha256'],
        'items': len(items), 'rows_with_photos': sum(bool(i['evidence']) for i in items),
        'evidence_images': sum(len(i['evidence']) for i in items)})
    return benchmark_summary(str(workspace))


def benchmark_summary(workspace_path: str) -> dict:
    workspace = Path(workspace_path).expanduser().resolve()
    manifest = load_manifest(workspace)
    if manifest.get('mode') != 'legacy_benchmark':
        raise ValueError('Not a legacy benchmark workspace')
    items = manifest['items']
    return {
        'mode': manifest['mode'], 'total_rows': len(items),
        'rows_with_photos': sum(bool(i['evidence']) for i in items),
        'photos': sum(len(i['evidence']) for i in items),
        'unique_photos': len({e['sha256'] for i in items for e in i['evidence']}),
        'rows_without_photos': sum(not i['evidence'] for i in items),
        'model_attempted_rows': sum(i['vision']['status'] not in ('NOT_RUN', 'NO_IMAGE') for i in items),
        'model_candidate_rows': sum(i['vision']['status'] == 'CANDIDATES_ONLY' for i in items),
        'model_error_rows': sum(i['vision']['status'] == 'ERROR_REQUIRES_REVIEW' for i in items),
        'model_accuracy': None,
        'reason': 'Accuracy needs a configured vision model and independent human adjudication; historical assertions are not automatically proven.'
    }
