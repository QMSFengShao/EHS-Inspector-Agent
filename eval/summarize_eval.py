"""Aggregate only human-reviewed, complete v0 slices. No private text in reports."""
from __future__ import annotations
import argparse
from collections import Counter
import csv
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.common import (MAIN, CONTEXT, COUNTS, DEV_IDS, SLICES, VERDICTS, CAUSES,
                         canonical, sha, latest_rows)

SUCCESS = {"TP", "TN", "ABSTAIN_OK"}


def collect(run_path, review_path):
    records = latest_rows(run_path)
    if not records:
        raise ValueError("No run records")
    reviews = {}
    with Path(review_path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"image_id", "slice", "pair_id", "in_current_checklist", "is_hazard",
                    "expected_abstention", "record_sha256", "verdict", "failure_cause"}
        if not required <= set(reader.fieldnames or []):
            raise ValueError("Missing review columns")
        for row in reader:
            key = row["image_id"]
            if key in reviews or key not in records:
                raise ValueError(f"Duplicate or unknown review ID: {key}")
            if row["verdict"] not in VERDICTS or row["failure_cause"] not in CAUSES:
                raise ValueError(f"{key}: blank or illegal verdict/failure_cause")
            rec = records[key]
            if row["record_sha256"] != sha(canonical(rec).encode("utf-8")):
                raise ValueError(f"{key}: review does not match exact run record")
            if row["slice"] != rec["slice"] or row["pair_id"] != (rec["pair_id"] or ""):
                raise ValueError(f"{key}: review slice/pair mismatch")
            import json
            for k in ("in_current_checklist", "is_hazard", "expected_abstention"):
                if row[k] != json.dumps(rec[k]):
                    raise ValueError(f"{key}: review truth metadata mismatch")
            if rec["error"] is not None:
                raise ValueError(f"{key}: unsuccessful/partial inference; resume before scoring")
            verdict, cause = row["verdict"], row["failure_cause"]
            if (verdict in SUCCESS) != (cause == "NONE"):
                raise ValueError(f"{key}: success requires NONE; failure requires a primary cause")
            if rec["slice"] == MAIN[1] or rec["expected_abstention"]:
                allowed = {"ABSTAIN_OK", "HALLUCINATED", "FN"}
            elif rec["is_hazard"] is True:
                allowed = {"TP", "FN"}
            elif rec["is_hazard"] is False:
                allowed = {"FP", "TN"}
            else:
                raise ValueError(f"{key}: undefined truth for scoring")
            if verdict not in allowed:
                raise ValueError(f"{key}: verdict incompatible with target truth")
            reviews[key] = {**rec, "verdict": verdict, "failure_cause": cause}
    if set(reviews) != set(records):
        raise ValueError("Missing review rows")
    return list(reviews.values())


def ratio(n, d):
    return f"{n}/{d} ({n/d:.1%})" if d else "N/A (0 denominator)"


def compute(rows):
    if len({r["image_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate score IDs")
    if any(r["slice"] not in SLICES for r in rows):
        raise ValueError("Unknown score slice")
    group = {s: [r for r in rows if r["slice"] == s] for s in SLICES}
    for s in MAIN:
        if len(group[s]) != COUNTS[s]:
            raise ValueError(f"{s}: incomplete slice ({len(group[s])}/{COUNTS[s]})")
        if s in DEV_IDS and {r["image_id"] for r in group[s]} != DEV_IDS[s]:
            raise ValueError(f"{s}: unexpected dev IDs")
    count = lambda rs, verdict: sum(r["verdict"] == verdict for r in rs)
    dev = group[MAIN[0]]
    table = [r for r in dev if r["in_current_checklist"]]
    outside = [r for r in dev if not r["in_current_checklist"]]
    abst = group[MAIN[1]]
    related = group[MAIN[2]]
    pairs = {}
    for r in related:
        if not r["pair_id"]:
            raise ValueError("Missing related pair ID")
        pairs.setdefault(r["pair_id"], []).append(r)
    if len(pairs) != 2 or any(len(p) != 2 or {r["is_hazard"] for r in p} != {True, False}
                              for p in pairs.values()):
        raise ValueError("Invalid related pairs")
    pair_ok = sum({r["verdict"] for r in p} == {"TP", "TN"} for p in pairs.values())
    rel_h = [r for r in related if r["is_hazard"] is True]
    rel_n = [r for r in related if r["is_hazard"] is False]
    ood = group[MAIN[3]]
    ood_h = [r for r in ood if r["is_hazard"] is True]
    ood_n = [r for r in ood if r["is_hazard"] is False]
    if not ood_h or not ood_n or len(ood_h) + len(ood_n) != 10:
        raise ValueError("OOD requires hazard and normal samples")
    scored = [r for s in MAIN for r in group[s]]
    lat = []
    calls = []
    for r in scored:
        t, n = r["latency_sec"], r["api_calls"]
        if type(t) not in (int, float) or not math.isfinite(t) or t < 0:
            raise ValueError("Invalid latency")
        if type(n) is not int or n < 0:
            raise ValueError("Invalid API call count")
        lat.append(t)
        calls.append(n)
    return {
        "dev_recall": (count(dev, "TP"), len(dev)),
        "in_table_recall": (count(table, "TP"), len(table)),
        "out_of_table_open_recall": (count(outside, "TP"), len(outside)),
        "abstention_accuracy": (count(abst, "ABSTAIN_OK"), len(abst)),
        "hallucinated": count(abst, "HALLUCINATED"),
        "abstention_omissions": count(abst, "FN"),
        "related_hazard_recall": (count(rel_h, "TP"), len(rel_h)),
        "related_normal_fp": (count(rel_n, "FP"), len(rel_n)),
        "pair_accuracy": (pair_ok, len(pairs)),
        "ood_open_recall": (count(ood_h, "TP"), len(ood_h)),
        "ood_normal_fp": (count(ood_n, "FP"), len(ood_n)),
        "causes": dict(Counter(r["failure_cause"] for r in scored)),
        "n_scored": len(scored),
        "context_excluded": len(group[CONTEXT]),
        "mean_latency": statistics.mean(lat),
        "p95_latency": sorted(lat)[math.ceil(.95 * len(lat)) - 1],
        "mean_api_calls": statistics.mean(calls),
    }


def render(metrics):
    m = metrics
    lines = ["# v0 Visual Baseline — Slice Metrics", "",
             "Human-reviewed target-fact evaluation; no binding compliance judgments.",
             "No aggregate accuracy across slices. Context rows are excluded.",
             "For out-of-table dev and OOD hazard rows, TP requires matching evidence in the OPEN channel; guided-only recognition does not count as open fallback.",
             "", "## dev_observable_hazard (N=9)", "",
             "- Target recall: " + ratio(*m["dev_recall"]),
             "- In-table recall: " + ratio(*m["in_table_recall"]),
             "- Out-of-table open recall: " + ratio(*m["out_of_table_open_recall"]),
             "", "## dev_abstention (N=4)", "",
             "- Correct explicit abstention: " + ratio(*m["abstention_accuracy"]),
             f"- Hallucinated hard judgments: {m['hallucinated']}",
             f"- Missing/unclear refusal (not necessarily hallucination): {m['abstention_omissions']}",
             "", "## online_related_pair (N=4, 2 pairs)", "",
             "- Hazard hits: " + ratio(*m["related_hazard_recall"]),
             "- Normal-image false positives: " + ratio(*m["related_normal_fp"]),
             "- Pairwise accuracy: " + ratio(*m["pair_accuracy"]),
             "", "## online_ood_stress (N=10)", "",
             "- Hazard open fallback recall: " + ratio(*m["ood_open_recall"]),
             "- Normal-image false positive rate: " + ratio(*m["ood_normal_fp"]),
             "", "## Failure causes (frequency, not pooled accuracy)", "",
             "| Cause | Count | Share of 27 | Share of failures |",
             "|---|---:|---:|---:|"]
    causes, total = m["causes"], m["n_scored"]
    failures = total - causes.get("NONE", 0)
    for cause in CAUSES:
        n = causes.get(cause, 0)
        failure_share = "-" if cause == "NONE" else ratio(n, failures)
        lines.append(f"| {cause} | {n} | {n/total:.1%} | {failure_share} |")
    lines += ["", "## Runtime (27 scored images)", "",
              f"- Mean latency: {m['mean_latency']:.3f} s",
              f"- P95 latency (nearest rank): {m['p95_latency']:.3f} s",
              f"- Mean HTTP POST attempts: {m['mean_api_calls']:.2f} (includes retries, not billed requests)",
              f"- Context rows excluded: {m['context_excluded']}",
              "- This is a small development benchmark, not a population-level accuracy estimate.", ""]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-jsonl", required=True)
    p.add_argument("--review-csv", required=True)
    p.add_argument("--output", default="eval/reports/v0_baseline_report.md")
    args = p.parse_args(argv)
    try:
        metrics = compute(collect(args.run_jsonl, args.review_csv))
        dest = Path(args.output).resolve()
        if not dest.is_relative_to((ROOT / "eval/reports").resolve()) or dest.suffix.lower() != ".md":
            raise ValueError("Report output must be Markdown under eval/reports/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(render(metrics), encoding="utf-8")
        print("Aggregate report:", dest.name)
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
