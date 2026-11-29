"""Blind v0 evaluator. Reuse the production generator; observe, never alter."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image, ImageOps
import requests
from eval.common import (MAIN, SLICES, ROOT, canonical, sha, load_manifest,
                         image_path, output_path, source_fingerprint, latest_rows, append_row)

REVIEW_FIELDS = ("image_id", "slice", "pair_id", "in_current_checklist", "is_hazard",
                 "expected_abstention", "ground_truth_fact", "routed_check_ids",
                 "model_summary", "error", "record_sha256", "verdict", "failure_cause")


def detect_overlays(path):
    """Conservative edge/player heuristic; not OCR or proof of no spoilers."""
    with Image.open(path) as original:
        im = ImageOps.exif_transpose(original).convert("L")
        im.thumbnail((320, 320), Image.Resampling.BOX)
        w, h = im.size
        pixels = list(im.getdata())
    if min(w, h) < 16:
        return ["image too small for reliable overlay heuristic"]
    rows = [pixels[y*w:(y+1)*w] for y in range(h)]
    cols = [pixels[x::w] for x in range(w)]
    def near_black(line):
        return sum(p <= 12 for p in line) / len(line) >= .97
    def edge_count(lines):
        count = 0
        for line in lines:
            if not near_black(line):
                break
            count += 1
        return count
    edges = {"left": (edge_count(cols), w), "right": (edge_count(reversed(cols)), w),
             "top": (edge_count(rows), h), "bottom": (edge_count(reversed(rows)), h)}
    findings = [f"large near-black {side} border ({n/size:.1%})"
                for side, (n, size) in edges.items() if n >= max(3, size * .025)]
    # Seek a dark lower band (not just solid black) containing bright horizontal
    # controls. A normal dark floor can trigger this heuristic.
    lower = rows[int(h * .85):]
    dark_band = sum(sum(p <= 30 for p in r) / w >= .80 for r in lower)
    bright_line = any(sum(p >= 155 for p in r) / w >= .30 for r in lower)
    if findings or (dark_band >= max(2, len(lower) // 3) and bright_line):
        findings.append("possible uncropped player screenshot; inspect bottom controls and text manually")
    return findings


def selected_rows(rows, slices=None, image_id=None):
    active = tuple(slices or MAIN)
    if not active or len(set(active)) != len(active) or not set(active) <= set(SLICES):
        raise ValueError("Unknown or duplicate slice")
    selected = [r for r in rows if r["slice"] in active and
                (image_id is None or r["image_id"] == image_id)]
    if not selected:
        raise ValueError("No samples selected; context requires explicit --slices")
    return selected


def crop_confirmed(row):
    return "DEV01_CROP_CONFIRMED" in row["preprocessing_notes"].splitlines()


def ready_check(row):
    if row["category"].startswith("TODO") or row["ground_truth_fact"].startswith("TODO"):
        raise ValueError("Unfilled ground-truth placeholder")
    if row["slice"] == MAIN[2] and not row["in_current_checklist"]:
        raise ValueError("Related pair must have a reviewed in-table target mapping")
    if row["in_current_checklist"] and not row["expected_check_ids"]:
        raise ValueError("In-table target needs expected_check_ids")


def inspect_inputs(rows, root=ROOT, dry_run=False):
    from demo_server.inference import prepare_photo
    inspected = {}
    errors = []
    for row in rows:
        key = row["image_id"]
        try:
            path = image_path(row, root)
            blob = path.read_bytes()
            # Actual production validation and normalization, no network.
            photo = prepare_photo(blob)
            import io
            with Image.open(io.BytesIO(blob)) as source:
                orig_size = list(source.size)
            processed = [photo.width, photo.height]
            warnings = detect_overlays(path)
            if key == "dev_01" and not crop_confirmed(row):
                warnings.append("dev_01 requires manual crop confirmation (separate DEV01_CROP_CONFIRMED line)")
            for warning in warnings:
                print(f"WARNING {key}: {warning}")
            if key == "dev_01" and not dry_run:
                if not crop_confirmed(row):
                    raise ValueError("Required dev_01 crop confirmation missing")
                if warnings:
                    raise ValueError("dev_01 still has suspected uncropped overlays; inspect and crop")
            ready_check(row)
            inspected[key] = {"path": path, "orig_size": orig_size,
                              "processed_size": processed,
                              "original_sha256": photo.original_sha256,
                              "processed_sha256": photo.sha256}
            print(f"{key}: {orig_size[0]}x{orig_size[1]} -> {processed[0]}x{processed[1]}")
        except Exception as exc:
            # Only local validation errors here, never provider responses or credentials.
            errors.append(f"{key}: {exc}")
    if errors:
        for message in errors:
            print("ERROR", message, file=sys.stderr)
        raise ValueError(f"Preflight failed for {len(errors)} sample(s); no API called")
    return inspected


def provider_info(provider, production_sha):
    keys = ("model", "remote", "api_type", "reasoning_effort", "stream_responses",
            "provider_mode", "proxy_mode")
    info = {k: provider.get(k) for k in keys}
    info["endpoint_sha256"] = sha(str(provider.get("endpoint", "")).encode("utf-8"))
    info["production_sha256"] = production_sha
    info["language"] = "zh"
    info["law_rag_enabled"] = False
    info["check_batch_size"] = 5
    info["timeout_sec"] = 360
    info["api_call_unit"] = "HTTP POST attempts including safe retries; not provider billing"
    return info


def infer_one(image_bytes, provider):
    """The only model input is a PreparedPhoto plus fixed production options.

    Runtime observers delegate exactly once to the original call. They do not
    inject truth, alter routing, rewrite prompts or replay any request.
    """
    from demo_server import inference
    start = time.monotonic()
    counters = {"api_calls": 0, "stage_calls": 0}
    trace = []
    event_trace = []
    routed_ids = []
    raw_route = inference.retrieve_checks
    raw_stage = inference._post_stage
    raw_request = requests.sessions.Session.request
    data = None
    scene_tags, visible_objects = [], []
    error = None

    def observe_route(*args, **kwargs):
        out = raw_route(*args, **kwargs)
        routed_ids[:] = [c["id"] for c in out]
        return out

    def observe_stage(*args, **kwargs):
        counters["stage_calls"] += 1
        stage = kwargs.get("stage", "unknown")
        try:
            response = raw_stage(*args, **kwargs)
        except Exception as exc:
            trace.append({"stage": stage, "error": type(exc).__name__})
            raise
        # Snapshot the raw model JSON; production may mutate it in place.
        trace.append({"stage": stage, "output": json.loads(canonical(response))})
        return response

    def observe_request(session, method, url, *args, **kwargs):
        if method.upper() == "POST":
            counters["api_calls"] += 1
        return raw_request(session, method, url, *args, **kwargs)

    try:
        photo = inference.prepare_photo(image_bytes)
        with patch.object(inference, "retrieve_checks", observe_route), \
             patch.object(inference, "_post_stage", observe_stage), \
             patch.object(requests.sessions.Session, "request", observe_request):
            for event in inference.run_demo(photo, provider=provider, check_batch_size=5,
                                            timeout=360, law_rag_enabled=False,
                                            language="zh", checkpoint=None):
                if event.get("event") == "result":
                    data = event["data"]
                else:
                    event_trace.append(event)
                    if event.get("event") == "stage_done" and event.get("step") == 1:
                        scene_tags = event["scene_tags"]
                        visible_objects = event["visible_objects"]
        if data is None:
            error = "NO_RESULT"
        elif data.get("failed_check_ids") or data.get("status") != "CANDIDATES_READY":
            error = "PARTIAL_OR_UNEXPECTED_RESULT"
    except Exception as exc:
        # Never log arbitrary exception strings (may contain provider or private data).
        error = type(exc).__name__

    data = data or {}
    open_candidates = data.get("open_candidates", [])
    guided_results = data.get("guided_results", [])
    return {
        "scene_tags": data.get("scene_tags", scene_tags),
        "visible_objects": data.get("visible_objects", visible_objects),
        "routed_check_ids": [c["id"] for c in data["checks"]] if "checks" in data else routed_ids,
        "open_candidates": open_candidates,
        "guided_results": guided_results,
        # Production does not expose a merged final_findings field. Preserve its
        # two output channels without inventing a merged legal conclusion.
        "final_findings": {"open_candidates": open_candidates, "guided_results": guided_results},
        "production_result": data or None,
        "stage_trace": trace,
        "event_trace": event_trace,
        "latency_sec": round(time.monotonic() - start, 6),
        **counters, "error": error,
    }


def review_path(run_path):
    return run_path.with_name(run_path.stem + "_review.csv")


def write_review(run_path, records):
    target = review_path(run_path)
    previous = {}
    if target.exists():
        with target.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if tuple(reader.fieldnames or ()) != REVIEW_FIELDS:
                raise ValueError("Existing review CSV header differs; preserve it and use a new run file")
            for r in reader:
                if r["image_id"] in previous:
                    raise ValueError("Duplicate image_id in existing review CSV")
                previous[r["image_id"]] = r
    temp = target.with_name(target.name + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=REVIEW_FIELDS)
        writer.writeheader()
        for record in records.values():
            key = record["image_id"]
            digest = sha(canonical(record).encode("utf-8"))
            old = previous.get(key, {})
            keep = old.get("record_sha256") == digest
            summary = canonical({"scene": record["scene_tags"],
                                 "open": record["open_candidates"],
                                 "guided": record["guided_results"]})
            if len(summary) > 16000:
                summary = summary[:16000] + " [TRUNCATED: read full JSONL]"
            writer.writerow({
                "image_id": key, "slice": record["slice"], "pair_id": record["pair_id"] or "",
                "in_current_checklist": str(record["in_current_checklist"]).lower(),
                "is_hazard": json.dumps(record["is_hazard"]),
                "expected_abstention": str(record["expected_abstention"]).lower(),
                "ground_truth_fact": record["ground_truth_fact"],
                "routed_check_ids": ",".join(record["routed_check_ids"]),
                "model_summary": summary, "error": record["error"] or "",
                "record_sha256": digest,
                "verdict": old.get("verdict", "") if keep else "",
                "failure_cause": old.get("failure_cause", "") if keep else "",
            })
    os.replace(temp, target)
    return target


def execute(rows, manifest_rows, inspected, run_path, provider, info, resume=False):
    run_path.parent.mkdir(parents=True, exist_ok=True)
    if run_path.exists() and not resume:
        raise ValueError("Output already exists; use --resume or choose a new file")
    # Exclusive lock avoids concurrent duplicate billing. A crashed process
    # may leave a lock; remove it manually only after verifying it is stopped.
    lock = run_path.with_name(run_path.name + ".lock")
    with lock.open("x", encoding="ascii") as f:
        f.write(str(os.getpid()))
    try:
        records = latest_rows(run_path, repair_tail=resume)
        manifest_by_id = {r["image_id"]: r for r in manifest_rows}
        for key, previous in records.items():
            if key not in manifest_by_id:
                raise ValueError("Run contains ID not in manifest")
            if previous.get("model_info") != info:
                raise ValueError("Run provider/options/production source changed; use a new output")
            if previous.get("manifest_record_sha256") != sha(canonical(manifest_by_id[key]).encode("utf-8")):
                raise ValueError(f"{key}: manifest row changed; use a new output")
        for row in rows:
            key = row["image_id"]
            old = records.get(key)
            if old and old.get("original_image_sha256") != inspected[key]["original_sha256"]:
                raise ValueError(f"{key}: image changed; use a new output")
        for row in rows:
            key = row["image_id"]
            meta = inspected[key]
            old = records.get(key)
            if old and old["error"] is None:
                print(f"SKIP {key}: already complete")
                continue
            blob = meta["path"].read_bytes()
            if sha(blob) != meta["original_sha256"]:
                raise ValueError(f"{key}: image changed since preflight")
            result = infer_one(blob, provider)
            item = {
                # Truth joins only AFTER infer_one() returns.
                **{field: row[field] for field in
                   ("image_id", "slice", "pair_id", "in_current_checklist", "is_hazard",
                    "single_photo_observable", "expected_abstention", "ground_truth_fact",
                    "expected_check_ids")},
                "model_info": info,
                "manifest_record_sha256": sha(canonical(row).encode("utf-8")),
                "orig_size": meta["orig_size"], "processed_size": meta["processed_size"],
                "original_image_sha256": meta["original_sha256"],
                "processed_image_sha256": meta["processed_sha256"],
                **result,
            }
            append_row(run_path, item)
            records[key] = item
            print(f"{'ERROR' if item['error'] else 'OK'} {key}: "
                  f"{item['api_calls']} HTTP attempts, {item['latency_sec']:.2f}s")
        review = write_review(run_path, records)
        print("Private JSONL:", run_path.name, "| review:", review.name)
        return int(any(r["error"] is not None for r in records.values()))
    finally:
        lock.unlink(missing_ok=True)


def main(argv=None, *, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default="eval/ground_truth.json")
    parser.add_argument("--slices", help="comma-separated slice names; default four main slices")
    parser.add_argument("--image-id")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", help="private eval/runs/<run_id>.jsonl")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--allow-remote", action="store_true",
                        help="explicit permission for remote provider; requires data-use authorization")
    args = parser.parse_args(argv)
    try:
        path = Path(args.manifest)
        path = (path if path.is_absolute() else root / path).resolve()
        # Inside-repo manifests must be in an explicitly ignored local location,
        # except for the checked-in placeholder template (dry-run only).
        if path.is_relative_to(root.resolve()):
            rel = path.relative_to(root.resolve()).as_posix()
            allowed = (rel == "eval/ground_truth.json" or rel.startswith(
                ("eval/runs/", "eval/private_images/", "eval/raw_outputs/")))
            if not allowed and not (args.dry_run and rel == "eval/ground_truth.template.json"):
                raise ValueError("Private manifest must use an ignored location")
        rows = load_manifest(path)
        selected = selected_rows(rows, args.slices.split(",") if args.slices else None, args.image_id)
        inspected = inspect_inputs(selected, root=root, dry_run=args.dry_run)
        if args.dry_run:
            sizes = [x["orig_size"] for x in inspected.values()]
            print(f"DRY RUN OK: {len(sizes)} images; original width "
                  f"{min(s[0] for s in sizes)}..{max(s[0] for s in sizes)}, "
                  f"height {min(s[1] for s in sizes)}..{max(s[1] for s in sizes)}; 0 API calls")
            return 0
        if args.resume and not args.output:
            raise ValueError("--resume requires an explicit --output")
        if not args.output:
            args.output = "eval/runs/" + datetime.now(timezone.utc).strftime("v0_%Y%m%dT%H%M%S_%fZ") + ".jsonl"
        run_path = output_path(args.output, root)
        from dotenv import load_dotenv
        load_dotenv(root / ".env", override=False)
        from demo_server.inference import get_provider_settings
        try:
            provider = get_provider_settings()
        except Exception as exc:
            raise ValueError(f"Provider configuration failed ({type(exc).__name__}); configure local .env") from None
        if provider.get("remote") and not args.allow_remote:
            raise ValueError("Remote provider requires --allow-remote and explicit source-data permission")
        info = provider_info(provider, source_fingerprint(ROOT))
        return execute(selected, rows, inspected, run_path, provider, info, args.resume)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
