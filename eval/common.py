"""Manifest, privacy and scoring contracts for v0."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
MAIN = ("dev_observable_hazard", "dev_abstention", "online_related_pair", "online_ood_stress")
CONTEXT = "dev_context_dependent"
SLICES = MAIN + (CONTEXT,)
COUNTS = dict(zip(SLICES, (9, 4, 4, 10, 5)))
DEV_IDS = {
    MAIN[0]: {f"dev_{n:02}" for n in (1, 5, 7, 8, 9, 12, 13, 16, 23)},
    MAIN[1]: {f"dev_{n:02}" for n in (6, 10, 11, 17)},
    CONTEXT: {f"dev_{n:02}" for n in (2, 14, 15, 18, 24)},
}
VERDICTS = ("TP", "FN", "FP", "TN", "ABSTAIN_OK", "HALLUCINATED")
CAUSES = ("NONE", "IMAGE_BLUR_OR_RES", "CHECKLIST_GAP_OR_ROUTING",
          "PROMPT_OVER_CONSERVATIVE", "MISSING_AREA_CONTEXT", "VLM_VISION_BLIND_SPOT",
          "FALSE_POSITIVE_OVERTRIGGER")
FIELDS = ("image_id", "file", "slice", "pair_id", "category", "area_context",
          "single_photo_observable", "is_hazard", "expected_abstention",
          "in_current_checklist", "expected_check_ids", "ground_truth_fact", "preprocessing_notes")

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def sha(blob):
    return hashlib.sha256(blob).hexdigest()

def _unique_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON field: {key}")
        obj[key] = value
    return obj

def _loads(text):
    return json.loads(text, object_pairs_hook=_unique_json,
                      parse_constant=lambda v: (_ for _ in ()).throw(ValueError("Non-finite JSON constant")))

def _validate(value, spec, label):
    # Strict dependency-free validation of the JSON Schema subset used here.
    allowed = spec.get("type")
    types = allowed if isinstance(allowed, list) else [allowed]
    matches = {"object": lambda: isinstance(value, dict), "array": lambda: isinstance(value, list),
               "string": lambda: isinstance(value, str), "boolean": lambda: type(value) is bool,
               "null": lambda: value is None}
    if allowed and not any(matches[t]() for t in types):
        raise ValueError(f"{label}: expected {allowed}")
    if "enum" in spec and value not in spec["enum"]:
        raise ValueError(f"{label}: invalid enum")
    if isinstance(value, str):
        if len(value) < spec.get("minLength", 0) or ("pattern" in spec and not re.search(spec["pattern"], value)):
            raise ValueError(f"{label}: invalid string")
    if isinstance(value, list):
        if not spec.get("minItems", 0) <= len(value) <= spec.get("maxItems", float("inf")):
            raise ValueError(f"{label}: wrong array size")
        if spec.get("uniqueItems") and len({canonical(x) for x in value}) != len(value):
            raise ValueError(f"{label}: duplicate items")
        for n, item in enumerate(value):
            _validate(item, spec.get("items", {}), f"{label}[{n}]")
    if isinstance(value, dict):
        missing = set(spec.get("required", [])) - value.keys()
        props = spec.get("properties", {})
        extra = value.keys() - props.keys() if spec.get("additionalProperties") is False else set()
        if missing or extra:
            raise ValueError(f"{label}: missing={sorted(missing)}, extra={sorted(extra)}")
        for k, v in value.items():
            if k in props:
                _validate(v, props[k], f"{label}.{k}")

def load_manifest(path):
    rows = _loads(Path(path).read_text(encoding="utf-8-sig"))
    schema = _loads((ROOT / "eval/schema.json").read_text(encoding="utf-8"))
    _validate(rows, schema, "manifest")
    ids = [r["image_id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate image_id")
    for name, count in COUNTS.items():
        group = [r for r in rows if r["slice"] == name]
        if len(group) != count:
            raise ValueError(f"{name}: expected {count}, got {len(group)}")
        if name in DEV_IDS and {r["image_id"] for r in group} != DEV_IDS[name]:
            raise ValueError(f"{name}: unexpected dev IDs")
    from eval.audit_checklist_coverage import audit
    from ehs_harness.checklist import load_checks
    expected = {x["image_id"]: x["check_ids"] for x in audit()["rows"]}
    valid_ids = {x["id"] for x in load_checks()}
    pairs = {}
    for r in rows:
        cid, group = r["image_id"], r["slice"]
        if not set(r["expected_check_ids"]) <= valid_ids:
            raise ValueError(f"{cid}: unknown check_id")
        if r["expected_check_ids"] and not r["in_current_checklist"]:
            raise ValueError(f"{cid}: out-of-table item has expected IDs")
        if group == MAIN[0]:
            if not r["single_photo_observable"] or r["is_hazard"] is not True or r["expected_abstention"]:
                raise ValueError(f"{cid}: observable target contract")
            if r["expected_check_ids"] != expected[cid] or r["in_current_checklist"] != bool(expected[cid]):
                raise ValueError(f"{cid}: static coverage mismatch")
        elif group == MAIN[1]:
            if r["single_photo_observable"] or not r["expected_abstention"] or r["is_hazard"] is not None:
                raise ValueError(f"{cid}: abstention contract")
        elif group in MAIN[2:]:
            if type(r["is_hazard"]) is not bool or not r["single_photo_observable"] or r["expected_abstention"]:
                raise ValueError(f"{cid}: online sample contract")
        if group == MAIN[2]:
            if not r["pair_id"]:
                raise ValueError(f"{cid}: missing pair_id")
            pairs.setdefault(r["pair_id"], []).append(r)
        elif r["pair_id"] is not None:
            raise ValueError(f"{cid}: pair_id only allowed in related pairs")
    if len(pairs) != 2 or any(len(p) != 2 or {x["is_hazard"] for x in p} != {True, False} for p in pairs.values()):
        raise ValueError("Expected two pairs, each one hazard and one normal image")
    for pair in pairs.values():
        if all(not r["category"].startswith("TODO") and not r["ground_truth_fact"].startswith("TODO")
               for r in pair):
            if (pair[0]["category"] != pair[1]["category"] or
                set(pair[0]["expected_check_ids"]) != set(pair[1]["expected_check_ids"]) or
                not all(r["in_current_checklist"] and r["expected_check_ids"] for r in pair)):
                raise ValueError("Related pair must share one reviewed in-table target mapping")
    ood = [r["is_hazard"] for r in rows if r["slice"] == MAIN[3]]
    if set(ood) != {True, False}:
        raise ValueError("OOD requires both hazard and normal samples")
    return rows

def image_path(row, root=ROOT):
    base = (root / "eval/private_images").resolve()
    rel = Path(row["file"])
    if rel.is_absolute() or ".." in rel.parts or rel.drive:
        raise ValueError(f"{row['image_id']}: file must be a safe relative path")
    candidate = (root / rel if rel.parts[:2] == ("eval", "private_images") else base / rel).resolve()
    if not candidate.is_relative_to(base):
        raise ValueError(f"{row['image_id']}: image escapes private_images")
    if not candidate.is_file():
        raise ValueError(f"{row['image_id']}: missing image: {row['file']}")
    return candidate

def output_path(path, root=ROOT):
    base = (root / "eval/runs").resolve()
    if not base.is_relative_to(root.resolve()):
        raise ValueError("Private run directory escapes repository")
    p = Path(path)
    p = (p if p.is_absolute() else root / p).resolve()
    if not p.is_relative_to(base) or p.suffix.lower() != ".jsonl":
        raise ValueError("Output must be a .jsonl under eval/runs/")
    return p

def source_fingerprint(root=ROOT):
    tracked = subprocess.check_output(["git", "ls-files", "-z", "--", "demo_server", "ehs_harness"], cwd=root)
    h = hashlib.sha256()
    for name in sorted(x for x in tracked.split(b"\0") if x):
        h.update(name + b"\0" + (root / os.fsdecode(name)).read_bytes() + b"\0")
    return h.hexdigest()

def latest_rows(path, repair_tail=False):
    path = Path(path)
    if not path.exists():
        return {}
    raw = path.read_bytes()
    lines = raw.splitlines(keepends=True)
    result = {}
    for i, line in enumerate(lines):
        try:
            item = _loads(line.decode("utf-8"))
        except (ValueError, UnicodeError):
            if repair_tail and i == len(lines) - 1 and not line.endswith(b"\n"):
                # Preserve damaged tail for diagnosis; only repair a torn final write.
                import time
                backup = path.with_name(path.name + f".torn-{time.time_ns()}")
                backup.write_bytes(line)
                with path.open("r+b") as f:
                    f.truncate(len(raw) - len(line))
                break
            raise ValueError(f"Invalid JSONL record at line {i+1}") from None
        if not isinstance(item, dict) or not isinstance(item.get("image_id"), str) or "error" not in item:
            raise ValueError(f"Malformed run record at line {i+1}")
        key = item["image_id"]
        if key in result and result[key]["error"] is None:
            raise ValueError(f"Duplicate completed ID: {key}")
        result[key] = item
    return result

def append_row(path, item):
    data = (canonical(item) + "\n").encode("utf-8")
    with path.open("ab+") as f:
        f.seek(0, 2)
        if f.tell():
            f.seek(-1, 2)
            if f.read(1) != b"\n":
                f.write(b"\n")
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
