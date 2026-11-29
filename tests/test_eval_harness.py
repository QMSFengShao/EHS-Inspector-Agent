"""Offline-only tests for the visual evaluation harness."""
import csv
import io
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from eval import audit_checklist_coverage as audit, common, run_eval as runner, summarize_eval as summary
from demo_server import inference


def make_image(path, black_border=False):
    image = Image.new("RGB", (100, 80), (220, 180, 160))
    if black_border:
        ImageDraw.Draw(image).rectangle((0, 0, 19, 79), fill="black")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "JPEG", quality=100)


def local_manifest(root):
    rows = common.load_manifest(common.ROOT / "eval/ground_truth.template.json")
    target = root / "eval/ground_truth.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows, target


def rewrite_manifest(target, rows):
    target.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


def test_static_coverage_real_catalog():
    report = audit.audit()
    assert report["total"] == 18
    assert report["limit"] == 14
    assert set(report["generic"]) == {"G01", "G02", "G03", "G04"}
    assert len(report["scenes"]) == 9
    assert report["all_scene_excluded"] == ["S01", "S02", "V01", "P01"]
    classified = {r["image_id"]: r for r in report["rows"]}
    assert len(classified) == 9
    assert classified["dev_12"]["classification"] == "IN_TABLE_BUT_ROUTING_GAP"
    assert not classified["dev_12"]["en_object_only"]
    assert not classified["dev_12"]["zh_object_only"]
    assert classified["dev_12"]["explicit_scene"]
    assert classified["dev_07"]["classification"] == "CHECKLIST_MISSING"
    assert classified["dev_13"]["check_ids"] == ["E02"]
    assert "5/9 (55.6%)" in audit.render(report)
    template = common.load_manifest(common.ROOT / "eval/ground_truth.template.json")
    for row in template:
        if row["image_id"] in classified:
            expected = classified[row["image_id"]]["check_ids"]
            assert row["expected_check_ids"] == expected
            assert row["in_current_checklist"] == bool(expected)
    assert len(template) == 32
    assert len(runner.selected_rows(template)) == 27


def test_schema_rejects_unknown_or_invalid_fields(tmp_path):
    rows, path = local_manifest(tmp_path)
    rows[0]["secret_extra"] = True
    rewrite_manifest(path, rows)
    with pytest.raises(ValueError, match="extra"):
        common.load_manifest(path)
    del rows[0]["secret_extra"]
    rows[0]["is_hazard"] = 1
    rewrite_manifest(path, rows)
    with pytest.raises(ValueError, match="expected"):
        common.load_manifest(path)


def test_dry_run_missing_and_black_border(tmp_path, monkeypatch, capsys):
    rows, path = local_manifest(tmp_path)
    def forbidden(*args, **kwargs):
        pytest.fail("Dry-run must not touch provider or model")
    monkeypatch.setattr(inference, "run_demo", forbidden)
    monkeypatch.setattr(inference, "get_provider_settings", forbidden)
    args = ["--image-id", "dev_01", "--dry-run"]
    assert runner.main(args, root=tmp_path) == 2
    assert "missing image" in capsys.readouterr().err
    make_image(tmp_path / "eval/private_images/dev_01.jpg", black_border=True)
    assert runner.main(args, root=tmp_path) == 0
    output = capsys.readouterr().out
    assert "WARNING dev_01" in output
    assert "near-black left border" in output
    assert "possible uncropped player screenshot" in output
    assert "0 API calls" in output
    assert not (tmp_path / "eval/runs").exists()
    assert runner.main(["--image-id", "dev_01"], root=tmp_path) == 2
    assert "crop confirmation missing" in capsys.readouterr().err


def test_resume_blind_input_and_review_preservation(tmp_path, monkeypatch, capsys):
    rows, path = local_manifest(tmp_path)
    selected = [r for r in rows if r["slice"] == common.MAIN[0]]
    for row in selected:
        make_image(tmp_path / "eval/private_images" / row["file"])
        if row["image_id"] == "dev_01":
            row["preprocessing_notes"] += "\nDEV01_CROP_CONFIRMED"
    rewrite_manifest(path, rows)
    provider = {"model": "stub", "remote": False, "api_type": "chat",
                "endpoint": "http://127.0.0.1:1234/v1/chat/completions", "key": "test-secret"}
    monkeypatch.setattr(inference, "get_provider_settings", lambda: provider)
    seen = []
    def fake_run(photo, **kwargs):
        assert isinstance(photo, inference.PreparedPhoto)
        assert kwargs == dict(provider=provider, check_batch_size=5, timeout=360,
                              law_rag_enabled=False, language="zh", checkpoint=None)
        seen.append(photo.original_sha256)
        checks = inference.retrieve_checks(["machinery"], ["conveyor"])
        yield {"event": "stage_done", "step": 1, "scene_tags": ["machinery"], "visible_objects": ["conveyor"]}
        yield {"event": "result", "data": {"status": "CANDIDATES_READY",
                "scene_tags": ["machinery"], "visible_objects": ["conveyor"],
                "checks": checks, "open_candidates": [], "guided_results": [],
                "failed_check_ids": []}}
    monkeypatch.setattr(inference, "run_demo", fake_run)
    base = ["--output", "eval/runs/v0.jsonl"]
    assert runner.main(base + ["--image-id", "dev_05"], root=tmp_path) == 0
    assert len(seen) == 1
    run_path = tmp_path / "eval/runs/v0.jsonl"
    review_path = runner.review_path(run_path)
    with review_path.open(encoding="utf-8-sig", newline="") as f:
        items = list(csv.DictReader(f))
    items[0].update(verdict="TP", failure_cause="NONE")
    with review_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=runner.REVIEW_FIELDS)
        writer.writeheader()
        writer.writerows(items)
    assert runner.main(base + ["--slices", common.MAIN[0], "--resume"], root=tmp_path) == 0
    assert len(seen) == 9
    assert "SKIP dev_05" in capsys.readouterr().out
    results = common.latest_rows(run_path)
    assert len(results) == 9
    assert results["dev_05"]["api_calls"] == 0
    assert results["dev_05"]["model_info"]["law_rag_enabled"] is False
    assert "test-secret" not in run_path.read_text(encoding="utf-8")
    assert provider["endpoint"] not in run_path.read_text(encoding="utf-8")
    with review_path.open(encoding="utf-8-sig", newline="") as f:
        review = {r["image_id"]: r for r in csv.DictReader(f)}
    assert review["dev_05"]["verdict"] == "TP"
    assert review["dev_07"]["verdict"] == ""
    assert runner.main(base + ["--slices", common.MAIN[0], "--resume"], root=tmp_path) == 0
    assert len(seen) == 9
    # Changed metadata or bytes must not silently mix baselines.
    rows[1]["ground_truth_fact"] += " changed"
    rewrite_manifest(path, rows)
    assert runner.main(base + ["--image-id", "dev_05", "--resume"], root=tmp_path) == 2
    assert len(seen) == 9


def test_real_generator_trace_and_partial(monkeypatch):
    # Reuse actual production generator and routing, fake stage/API only.
    prompts = []
    def fake_stage(provider, prompt, items, **kwargs):
        stage = kwargs["stage"]
        prompts.append(stage)
        if stage == "scene":
            return {"scene_tags": ["machinery"], "visible_objects": ["conveyor"]}
        if stage == "open":
            return {"observations": []}
        return {"results": []}  # intentionally invalid guided payload
    monkeypatch.setattr(inference, "_post_stage", fake_stage)
    b = io.BytesIO()
    Image.new("RGB", (80, 60), "white").save(b, "JPEG")
    r = runner.infer_one(b.getvalue(), {"model": "stub", "remote": False})
    assert r["error"] == "PARTIAL_OR_UNEXPECTED_RESULT"
    assert r["scene_tags"] == ["machinery"]
    assert "M01" in r["routed_check_ids"]
    assert [s["stage"] for s in r["stage_trace"]] == prompts
    assert r["stage_calls"] == len(prompts)
    assert r["api_calls"] == 0
    assert r["production_result"]["failed_check_ids"]
    assert r["final_findings"] == {"open_candidates": [], "guided_results": []}


def test_resume_torn_tail_and_failed_records(tmp_path):
    p = tmp_path / "run.jsonl"
    common.append_row(p, {"image_id": "a", "error": "Timeout"})
    common.append_row(p, {"image_id": "a", "error": None})
    with p.open("ab") as f:
        f.write(b'{"image_id":"b"')
    with pytest.raises(ValueError, match="Invalid JSONL"):
        common.latest_rows(p)
    assert common.latest_rows(p, repair_tail=True) == {"a": {"image_id": "a", "error": None}}
    assert list(tmp_path.glob("*.torn-*"))
    common.append_row(p, {"image_id": "b", "error": None})
    assert len(common.latest_rows(p)) == 2


def scoring_fixture(tmp_path):
    rows = common.load_manifest(common.ROOT / "eval/ground_truth.template.json")
    path = tmp_path / "v0.jsonl"
    records = {}
    for i, row in enumerate(runner.selected_rows(rows), 1):
        key = row["image_id"]
        r = {**row, "latency_sec": i, "api_calls": 3, "error": None,
             "scene_tags": [], "visible_objects": [], "routed_check_ids": [],
             "open_candidates": [], "guided_results": []}
        common.append_row(path, r)
        records[key] = r
    review_path = runner.write_review(path, records)
    with review_path.open(encoding="utf-8-sig", newline="") as f:
        review = list(csv.DictReader(f))
    for r in review:
        rec = records[r["image_id"]]
        key = r["image_id"]
        verdict = ("ABSTAIN_OK" if rec["expected_abstention"] else
                   "TP" if rec["is_hazard"] else "TN")
        verdict = {"dev_05": "FN", "dev_07": "FN", "dev_06": "HALLUCINATED",
                   "related_02_normal": "FP", "ood_01": "FN", "ood_06": "FP"}.get(key, verdict)
        r["verdict"] = verdict
        r["failure_cause"] = ("NONE" if verdict in summary.SUCCESS else
                              "FALSE_POSITIVE_OVERTRIGGER" if verdict in {"FP", "HALLUCINATED"} else
                              "CHECKLIST_GAP_OR_ROUTING")
    def save(items):
        with review_path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=runner.REVIEW_FIELDS)
            w.writeheader()
            w.writerows(items)
    save(review)
    return path, review_path, review, save


def test_four_slice_scoring(tmp_path):
    run, review, _, _ = scoring_fixture(tmp_path)
    m = summary.compute(summary.collect(run, review))
    assert m["dev_recall"] == (7, 9)
    assert m["in_table_recall"] == (4, 5)
    assert m["out_of_table_open_recall"] == (3, 4)
    assert m["abstention_accuracy"] == (3, 4)
    assert m["hallucinated"] == 1
    assert m["related_hazard_recall"] == (2, 2)
    assert m["related_normal_fp"] == (1, 2)
    assert m["pair_accuracy"] == (1, 2)
    assert m["ood_open_recall"] == (4, 5)
    assert m["ood_normal_fp"] == (1, 5)
    assert m["causes"]["CHECKLIST_GAP_OR_ROUTING"] == 3
    assert m["n_scored"] == 27
    assert m["p95_latency"] == 26
    assert m["mean_api_calls"] == 3
    report = summary.render(m)
    assert "Pairwise accuracy: 1/2 (50.0%)" in report
    assert "No aggregate accuracy" in report


@pytest.mark.parametrize("field,value", [("verdict", ""), ("verdict", "WRONG"),
                                         ("failure_cause", ""), ("failure_cause", "WRONG")])
def test_invalid_review_enum_rejected(tmp_path, field, value):
    run, review_path, review, save = scoring_fixture(tmp_path)
    review[0][field] = value
    save(review)
    with pytest.raises(ValueError, match="blank or illegal"):
        summary.collect(run, review_path)


def test_review_metadata_and_incomplete_slice_rejected(tmp_path):
    run, review_path, review, save = scoring_fixture(tmp_path)
    rows = summary.collect(run, review_path)
    with pytest.raises(ValueError, match="incomplete slice"):
        summary.compute(rows[:-1])
    review[0]["in_current_checklist"] = "false"
    save(review)
    with pytest.raises(ValueError, match="metadata mismatch"):
        summary.collect(run, review_path)
