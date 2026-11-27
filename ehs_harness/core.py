"""DOCX evidence intake, audit log, and OOXML-preserving reviewed export."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml.ns import qn
from lxml import etree

W_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
V_NS = 'urn:schemas-microsoft-com:vml'
NS = {'w': W_NS, 'a': A_NS, 'r': R_NS, 'v': V_NS}
VALID_DECISIONS = ('符合', '不符合', '不适用', '待核实')


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda: f.read(1024 * 1024), b''):
            h.update(data)
    return h.hexdigest()


def log_event(workspace: Path, event: str, details: dict[str, Any]) -> None:
    with (workspace / 'audit.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'at': utcnow(), 'event': event, **details}, ensure_ascii=False) + '\n')


def save_manifest(workspace: Path, manifest: dict[str, Any]) -> None:
    temp = workspace / 'manifest.json.tmp'
    temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(workspace / 'manifest.json')


def load_manifest(workspace: Path) -> dict[str, Any]:
    return json.loads((workspace / 'manifest.json').read_text(encoding='utf-8'))


def _cell_text(cell: Any) -> str:
    return cell.text.strip()


def _is_check_table(table: Any) -> bool:
    if len(table.rows) < 2 or len(table.columns) < 6:
        return False
    headers = [_cell_text(cell).replace(' ', '').replace('\n', '') for cell in table.rows[0].cells]
    return ('序号' in headers[0] and any('检查' in h for h in headers[1:4])
            and any('依据' in h or '标准' in h for h in headers)
            and any('结论' in h or '结果' in h for h in headers))


def _header_idx(table: Any, needles: tuple[str, ...], default: int) -> int:
    heads = [c.text.replace('\n', '').replace(' ', '') for c in table.rows[0].cells]
    for i, h in enumerate(heads):
        if any(needle in h for needle in needles):
            return i
    return default


def _read_row_images(cell: Any, document: Any, evidence_dir: Path, item_id: str) -> list[dict[str, Any]]:
    ids: list[str] = []
    for node in cell._tc.xpath('.//a:blip'):
        rid = node.get(qn('r:embed'))
        if rid:
            ids.append(rid)
    for node in cell._tc.iter(f'{{{V_NS}}}imagedata'):
        rid = node.get(qn('r:id'))
        if rid:
            ids.append(rid)
    output: list[dict[str, Any]] = []
    for index, rid in enumerate(ids, start=1):
        image_part = document.part.related_parts.get(rid)
        if image_part is None:
            raise ValueError(f'Broken image relationship {rid} for {item_id}')
        blob = image_part.blob
        ctype = getattr(image_part, 'content_type', 'application/octet-stream')
        suffix = mimetypes.guess_extension(ctype) or '.bin'
        if suffix == '.jpe':
            suffix = '.jpg'
        filename = f'{item_id}-image{index:02d}{suffix}'
        target = evidence_dir / filename
        target.write_bytes(blob)
        output.append({'evidence_id': f'{item_id}-e{index:02d}',
                       'file': f'evidence/{filename}', 'sha256': hashlib.sha256(blob).hexdigest(),
                       'mime': ctype, 'source_relationship_id': rid})
    return output


def ingest(docx_path: str, workspace_path: str) -> dict[str, Any]:
    source = Path(docx_path).expanduser().resolve()
    workspace = Path(workspace_path).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != '.docx':
        raise ValueError('Input must be an existing .docx file')
    if (workspace / 'manifest.json').exists():
        raise FileExistsError('Workspace already contains a manifest; use a new workspace to preserve audit history')
    workspace.mkdir(parents=True, exist_ok=True)
    evidence_dir = workspace / 'evidence'
    evidence_dir.mkdir(exist_ok=True)
    doc = Document(str(source))
    items: list[dict[str, Any]] = []
    table_locations: list[dict[str, Any]] = []
    for table_index, table in enumerate(doc.tables):
        if not _is_check_table(table):
            continue
        evidence_col = _header_idx(table, ('判断依据', '证据照片', '现场照片'), -1)
        if evidence_col < 0:
            # The original precheck source may have an actual-state column instead.
            # Never interpret its historic photos as NEW inspection evidence.
            evidence_col = -1
        law_col = _header_idx(table, ('依据标准', '检查依据', '法规依据'), 2)
        precheck_col = _header_idx(table, ('预检查记录', '实际情况'), 3)
        decision_col = _header_idx(table, ('现场结论', '检查结果'), 5)
        notes_col = _header_idx(table, ('备注',), len(table.columns) - 1)
        table_locations.append({'table_index': table_index, 'rows': len(table.rows),
                                'evidence_column': evidence_col, 'decision_column': decision_col})
        for row_index, row in enumerate(table.rows[1:], start=1):
            if not row.cells[0].text.strip():
                continue
            if decision_col >= len(row.cells):
                continue
            item_id = f't{table_index:02d}-r{row_index:03d}'
            evidence = (_read_row_images(row.cells[evidence_col], doc, evidence_dir, item_id)
                        if evidence_col >= 0 else [])
            items.append({'item_id': item_id, 'table_index': table_index, 'row_index': row_index,
                          'sequence': row.cells[0].text.strip(),
                          'requirement': row.cells[1].text.strip(),
                          'source_reference_unverified': row.cells[law_col].text.strip(),
                          'precheck_record_unverified': row.cells[precheck_col].text.strip(),
                          'original_conclusion_text': row.cells[decision_col].text.strip(),
                          'evidence': evidence,
                          'vision': {'status': 'NOT_RUN' if evidence else 'NO_IMAGE', 'observations': []},
                          'legal_validation': {'status': 'UNVERIFIED_SOURCE_TEXT', 'verified_clause_keys': []},
                          'human_review': {'decision': '待核实', 'reviewer': '', 'reviewed_at': '',
                                           'notes': '', 'override_reason': ''},
                          '_columns': {'decision': decision_col, 'notes': notes_col}})
    if not items:
        raise ValueError('No compatible inspection tables found. Input must include a check table with headings.')
    manifest = {'schema_version': 1, 'harness_version': '0.2.0',
                'created_at': utcnow(), 'source_docx': str(source),
                'source_sha256': sha256_file(source), 'tables': table_locations, 'items': items,
                'policy': {'automatic_conclusion_permitted': False,
                           'photo_alone_is_never_proof_of_compliance': True}}
    save_manifest(workspace, manifest)
    review_queue = {'source_sha256': manifest['source_sha256'], 'decisions': [
        {'item_id': i['item_id'], 'decision': '待核实', 'reviewer': '', 'notes': ''}
        for i in items]}
    (workspace / 'review_template.json').write_text(json.dumps(review_queue, ensure_ascii=False, indent=2), encoding='utf-8')
    log_event(workspace, 'ingest', {'source_sha256': manifest['source_sha256'],
                                    'items': len(items), 'evidence_images': sum(len(i['evidence']) for i in items)})
    return manifest


def review_item(workspace_path: str, item_id: str, decision: str, reviewer: str, notes: str,
                override_reason: str = '') -> dict[str, Any]:
    workspace = Path(workspace_path).expanduser().resolve()
    manifest = load_manifest(workspace)
    if decision not in VALID_DECISIONS:
        raise ValueError(f'Invalid decision; allowed: {VALID_DECISIONS}')
    if decision != '待核实' and (not reviewer.strip() or not notes.strip()):
        raise ValueError('A non-pending decision requires a named human reviewer and supporting notes')
    selected = next((i for i in manifest['items'] if i['item_id'] == item_id), None)
    if selected is None:
        raise KeyError(f'Unknown item ID: {item_id}')
    selected['human_review'] = {'decision': decision, 'reviewer': reviewer.strip(),
                                'reviewed_at': utcnow() if decision != '待核实' else '',
                                'notes': notes.strip(), 'override_reason': override_reason.strip()}
    save_manifest(workspace, manifest)
    log_event(workspace, 'human_review', {'item_id': item_id, 'decision': decision,
                                          'reviewer': reviewer.strip(), 'notes': notes.strip(),
                                          'override_reason': override_reason.strip()})
    return selected


def _replace_text_preserving_runs(cell: Any, new_text: str) -> None:
    # Keep paragraph and run style properties. Change only text nodes in target cell.
    text_nodes = cell.xpath('.//w:t', namespaces=NS)
    if text_nodes:
        text_nodes[0].text = new_text
        text_nodes[0].set(f'{{{W_NS}}}space', 'preserve')
        for node in text_nodes[1:]:
            node.text = ''
        return
    paragraph = cell.find(f'{{{W_NS}}}p')
    if paragraph is None:
        paragraph = etree.SubElement(cell, f'{{{W_NS}}}p')
    run = etree.SubElement(paragraph, f'{{{W_NS}}}r')
    t = etree.SubElement(run, f'{{{W_NS}}}t')
    t.text = new_text


def export_reviewed_docx(workspace_path: str, output_path: str, allow_zero_reviewed: bool = False) -> dict[str, Any]:
    workspace = Path(workspace_path).expanduser().resolve()
    manifest = load_manifest(workspace)
    if manifest.get('mode') == 'legacy_benchmark':
        raise ValueError('Benchmark mode cannot export safety findings; run the standard inspection workflow after human review')
    source = Path(manifest['source_docx'])
    target = Path(output_path).expanduser().resolve()
    if not source.is_file() or sha256_file(source) != manifest['source_sha256']:
        raise ValueError('Source DOCX changed since ingest; export halted to prevent stale document overwrite')
    if source == target:
        raise ValueError('Output must not overwrite the original DOCX')
    reviewed = [i for i in manifest['items'] if i['human_review']['decision'] != '待核实']
    if not reviewed and not allow_zero_reviewed:
        raise ValueError('No human-confirmed decisions; use --allow-zero-reviewed for a bytewise copy only')
    target.parent.mkdir(parents=True, exist_ok=True)
    if not reviewed:
        shutil.copy2(source, target)
        log_event(workspace, 'export_unchanged', {'target': str(target), 'sha256': sha256_file(target)})
        return {'output': str(target), 'reviewed_count': 0, 'output_sha256': sha256_file(target)}
    with zipfile.ZipFile(source) as zi:
        document_xml = zi.read('word/document.xml')
        root = etree.fromstring(document_xml)
        tables = root.xpath('.//w:body/w:tbl', namespaces=NS)
        for item in reviewed:
            table_idx, row_idx = item['table_index'], item['row_index']
            rows = tables[table_idx].xpath('./w:tr', namespaces=NS)
            cells = rows[row_idx].xpath('./w:tc', namespaces=NS)
            col_idx = item['_columns']['decision']
            if col_idx >= len(cells):
                raise ValueError(f'Unexpected merged table structure at {item["item_id"]}')
            _replace_text_preserving_runs(cells[col_idx], item['human_review']['decision'])
        new_xml = etree.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)
        with zipfile.ZipFile(target, 'w') as zo:
            for info in zi.infolist():
                contents = new_xml if info.filename == 'word/document.xml' else zi.read(info.filename)
                zo.writestr(info, contents)
    with zipfile.ZipFile(target) as zo:
        if zo.testzip() is not None:
            raise RuntimeError('DOCX ZIP checksum verification failed')
        # Every non-document part must remain byte-for-byte identical.
        with zipfile.ZipFile(source) as zi:
            for info in zi.infolist():
                if info.filename != 'word/document.xml' and zi.read(info.filename) != zo.read(info.filename):
                    raise RuntimeError(f'Unexpected part mutation: {info.filename}')
    result = {'output': str(target), 'reviewed_count': len(reviewed), 'output_sha256': sha256_file(target)}
    log_event(workspace, 'export_reviewed', result)
    return result
