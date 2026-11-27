"""Local, document-grounded reference RAG for EHS Inspector.

The source is the REFERENCES LIST in an operator-supplied DOCX, NOT an official
or independently verified law/standard corpus. The local index is never bundled
with the public demo. Retrieved matches are research leads for human review.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

INDEX_SCHEMA = 1
SOURCE_STATUS = "UNVERIFIED_SOURCE_TEXT"
_SOURCE_SECTION = {
    "1.2.1": "法律",
    "1.2.2": "行政法规",
    "1.2.3": "部门规章及规范性文件",
    "1.2.4": "标准规范",
}
_COMMON_GRAMS = {
    "安全", "生产", "检查", "有关", "相关", "是否", "要求", "情况",
    "规定", "规范", "标准", "过程", "现场", "企业", "应当", "设计",
    "可以", "一般", "主要", "以及", "或者", "进行", "内容", "设备",
}
_CODE = re.compile(r"(?:GBZ?|AQ|TSG)(?:\s*/\s*T)?[\s\-]*\d{1,6}(?:\.\d+)*(?:\s*[-—－]\s*(?:19|20)\d{2})?(?:\s*/\s*XG\d+\s*[-—－]\s*(?:19|20)\d{2})?", re.I)
_CJK = re.compile(r"[\u3400-\u9fff]+")
_ALNUM = re.compile(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*", re.I)
_NUMBERED_TITLE = re.compile(r"^\s*\d+\s*[.．、]\s*《([^》]{2,180})》")
_SOURCE_ROW = re.compile(r"^\s*1\.2\.([1-4])(?:\s|$)")
_SECTION_END = re.compile(r"^\s*1\.3(?:\s|$)")
_RISK_ASSOC = {
    "机械": ("机械", "防护装置", "带式输送机", "输送", "传动", "夹点"),
    "起重": ("起重", "特种设备", "吊装"),
    "电气": ("电气", "用电", "配电", "接地", "变电", "电击", "漏电"),
    "高处": ("高处", "平台", "防护栏杆", "梯", "坠落"),
    "消防": ("消防", "防火", "灭火", "疏散", "火灾", "应急照明"),
    "有限空间": ("有限空间", "通风", "缺氧"),
    "粉尘": ("粉尘", "职业", "卫生", "个人防护"),
    "车辆": ("运输", "车辆", "道路", "机动车"),
    "压力": ("压力容器", "气瓶", "特种设备"),
    "危险化学品": ("危险化学品", "化学品"),
    "应急": ("应急", "事故", "预案"),
    "建筑": ("建筑", "抗震", "结构", "防火"),
    "防雷": ("防雷", "接地"),
}

def index_path() -> Path:
    override = os.environ.get("EHS_LAW_RAG_INDEX", "").strip()
    if override:
        return Path(override).expanduser()
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:
        return Path(local) / "EHSInspectorAgent" / "rag" / "law_catalog.json"
    return Path.home() / ".local" / "share" / "EHSInspectorAgent" / "rag" / "law_catalog.json"

def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text or "")).lower().replace(" ", "")

def _grams(text: str) -> set[str]:
    normalized = _normalize(text)
    grams: set[str] = set()
    for chunk in _CJK.findall(normalized):
        if len(chunk) <= 2:
            if chunk and chunk not in _COMMON_GRAMS:
                grams.add(chunk)
            continue
        for n in (2, 3):
            grams.update(g for g in (chunk[i:i+n] for i in range(len(chunk) - n + 1))
                         if g not in _COMMON_GRAMS)
    for token in _ALNUM.findall(normalized):
        if len(token) >= 3:
            grams.add(token)
    return grams

def build_catalog(source: Path, dest: Path | None = None, *, source_name: str | None = None) -> dict[str, Any]:
    """Extract only the numbered references in DOCX section 1.2 (not the whole report).

    The input is read-only. No project narrative, drawings or photographs are
    copied to the index. Source dates and editions remain unverified.
    """
    from docx import Document

    source = Path(source)
    if not source.is_file() or source.suffix.lower() != ".docx":
        raise ValueError("An existing DOCX is required")
    raw = source.read_bytes()
    if not raw or len(raw) > 30 * 1024 * 1024:
        raise ValueError("Invalid or oversized DOCX")
    document = Document(source)
    section = ""
    entries: list[dict[str, Any]] = []
    for offset, paragraph in enumerate(document.paragraphs, 1):
        text = " ".join(paragraph.text.strip().split())
        is_heading = str(paragraph.style.name).lower().startswith('heading')
        if section and is_heading and _SECTION_END.match(text):
            break
        heading = _SOURCE_ROW.match(text) if is_heading else None
        if heading:
            section = "1.2." + heading.group(1)
            continue
        if section not in _SOURCE_SECTION:
            continue
        match = _NUMBERED_TITLE.match(text)
        if not match:
            continue
        title = match.group(1).strip()
        # Deliberately preserve exactly what this source report says, while
        # stripping any surrounding project metadata from the catalog.
        if not title:
            continue
        codes = list(dict.fromkeys(c.group().strip() for c in _CODE.finditer(text)))
        entries.append({
            "id": f"src2-ref-{len(entries) + 1:03d}",
            "category": _SOURCE_SECTION[section],
            "title": title[:180],
            "standard_codes": codes[:6],
            "source_section": section,
            "source_paragraph": offset,
            "source_excerpt": text[:600],
            "verification": SOURCE_STATUS,
        })
    if not entries:
        raise ValueError("No numbered 1.2 legal/standard references found in DOCX")
    catalog = {
        "schema_version": INDEX_SCHEMA,
        "source_name": Path(source_name).name if source_name else source.name,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "source_kind": "REPORT_REFERENCE_LIST_NOT_OFFICIAL_LAW_TEXT",
        "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "verification": SOURCE_STATUS,
        "records": entries,
    }
    destination = Path(dest) if dest else index_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Atomic replace prevents readers from observing a partially written index.
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        temporary.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return catalog

def _load() -> dict[str, Any] | None:
    path = index_path()
    if not path.is_file() or path.stat().st_size > 1_500_000:
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != INDEX_SCHEMA:
        return None
    records = data.get("records")
    if not isinstance(records, list) or not 1 <= len(records) <= 500:
        return None
    return data

def status() -> dict[str, Any]:
    try:
        catalog = _load()
    except (OSError, ValueError, TypeError):
        catalog = None
    if not catalog:
        return {"ready": False, "references_count": 0,
                "source_kind": "REPORT_REFERENCE_LIST_NOT_OFFICIAL_LAW_TEXT",
                "verification": "NOT_LOADED"}
    return {
        "ready": True,
        "references_count": len(catalog["records"]),
        "source_name": catalog["source_name"],
        "source_sha256": catalog["source_sha256"],
        "source_kind": catalog["source_kind"],
        "verification": SOURCE_STATUS,
        "categories": {
            name: sum(x.get("category") == name for x in catalog["records"])
            for name in _SOURCE_SECTION.values()
        },
    }

def search(query: str, *, top_k: int = 5) -> list[dict[str, Any]]:
    """Local lexical retrieval: no model download, no network and no generated laws."""
    if not isinstance(query, str):
        raise ValueError("Search query must be text")
    query = query.strip()
    if not query or len(query) > 2000:
        return []
    top_k = max(1, min(12, int(top_k)))
    try:
        catalog = _load()
    except (OSError, ValueError, TypeError):
        return []
    if catalog is None:
        return []
    query_norm = _normalize(query)
    grams = _grams(query)
    domain = {
        domain: any(word in query for word in (domain, *aliases))
        for domain, aliases in _RISK_ASSOC.items()
    }
    scored: list[tuple[float, dict[str, Any], list[str]]] = []
    for ref in catalog["records"]:
        title = str(ref["title"])
        norm = _normalize(title)
        title_grams = _grams(title)
        matching = grams & title_grams
        score = sum(2.0 if len(t) >= 3 else 1.2 for t in matching)
        causes: list[str] = sorted(matching, key=lambda x: (-len(x), x))[:4]
        for code in ref.get("standard_codes", []):
            if _normalize(code) in query_norm:
                score += 20
                causes.insert(0, code)
        if norm in query_norm and len(norm) > 3:
            score += 12
        if 2 <= len(query_norm) <= 24 and query_norm not in _COMMON_GRAMS and query_norm in norm:
            score += 9
        # Targeted domain boost only when topic and source title agree.
        for active, aliases in _RISK_ASSOC.items():
            if not domain[active]:
                continue
            overlap = [w for w in (active, *aliases) if w in title and len(w) > 1]
            if overlap:
                score += 4.0 * max(1, len(overlap))
                causes.extend(overlap[:2])
        if score < 2.4:
            continue
        scored.append((score, ref, list(dict.fromkeys(causes))[:5]))
    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    output = []
    for score, ref, causes in scored[:top_k]:
        output.append({
            "id": ref["id"],
            "title": ref["title"],
            "category": ref["category"],
            "standard_codes": ref["standard_codes"],
            "source_section": ref["source_section"],
            "source_paragraph": ref["source_paragraph"],
            "source_excerpt": ref["source_excerpt"],
            "match_terms": causes,
            "verification": SOURCE_STATUS,
        })
    return output

def retrieval_for_analysis(scene_tags: list[str], objects: list[str],
                           findings: list[dict], checks: list[dict],
                           *, top_k: int = 6) -> list[dict[str, Any]]:
    # These are search signals, NOT confirmed legal violations.
    bits = list(scene_tags[:8]) + list(objects[:16])
    for f in findings[:12]:
        for field in ("risk_candidate", "visible_fact"):
            if isinstance(f.get(field), str):
                bits.append(f[field][:160])
    for check in checks[:28]:
        if isinstance(check.get("question"), str):
            bits.append(check["question"][:180])
    # Existing scene tags are English category IDs; use Chinese synonyms to
    # discover references in the Chinese source list.
    tag_words = {
        "machinery": "机械 带式输送机 防护装置",
        "electrical": "电气 配电 接地 用电",
        "height": "高处作业 防护栏杆 平台 直梯",
        "egress": "消防 疏散 应急照明",
        "fire": "消防 防火 灭火器",
        "storage": "堆放 粉尘 物料",
        "vehicle": "厂内车辆 道路运输",
        "pressure": "压力容器 气瓶 特种设备",
    }
    bits.extend(tag_words[t] for t in scene_tags if t in tag_words)
    return search(" ".join(bits)[:2000], top_k=top_k)

def model_context(refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only bibliographic metadata is sent to the authorized visual model."""
    return [{
        "source_id": x["id"],
        "title": x["title"],
        "standard_codes": x.get("standard_codes", []),
        "source_section": x["source_section"],
        "source_paragraph": x["source_paragraph"],
        "status": SOURCE_STATUS,
    } for x in refs[:5]]
