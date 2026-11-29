"""Deterministic semantic coverage probes; never calls a model."""
from __future__ import annotations
import hashlib
import inspect
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from ehs_harness import checklist

# Explicit target-to-question review, not a keyword-based claim of equivalence.
# Adjacent questions that do not ask for the target fact are not coverage.
CASES = {
    "dev_01": ("Opening obstructed by diagonal metal structure", ["G01"], ["egress"], ["doorway", "车间出入口"], "G01 directly asks about bars/structures obstructing doors or passages; not proof of emergency-exit designation."),
    "dev_05": ("Exposed conveyor end roller without guard", ["M01", "M02"], ["machinery"], ["conveyor roller", "带式输送机"], "Both questions explicitly cover roller guarding or end rollers."),
    "dev_07": ("No catch plate/net below conveyor crossing stairs/walkway", [], ["machinery", "height"], ["conveyor over stairs", "输送机 跨越 楼梯"], "M02 asks about rollers, access and spill/accumulation, not catch plates or falling-material protection beneath an overhead conveyor."),
    "dev_08": ("Fixed ladder without cage; physical state only", [], ["height"], ["fixed ladder", "固定直梯"], "H02 asks about obstructed/damaged/discontinuous ladders; no cage question. H01 concerns edge guards, not ladder cages."),
    "dev_09": ("Platform guardrail without toe board", [], ["height"], ["platform guardrail", "平台栏杆"], "H01 asks about missing guardrails/handrails/covers, not toe boards beneath an existing guardrail."),
    "dev_12": ("Exposed motor cooling fan blades without cover", ["M01"], ["machinery"], ["motor cooling fan", "电机散热风扇"], "M01 covers rotating parts generally. Motor/fan alone is absent from machinery OBJECT_HINTS; the machinery scene tag is needed for these probes."),
    "dev_13": ("Pole-mounted transformer; no fence visible below; vegetation", ["E02"], ["electrical"], ["transformer", "变压器"], "E02 directly covers vegetation/access around transformers, only partial coverage of this compound target; no explicit fence-presence question. G03 is generic isolation, not an exact fence check."),
    "dev_16": ("Open floor cable trench without cover", ["G02"], ["electrical"], ["cable trench", "电缆沟"], "G02 explicitly covers open trenches and is always retrieved."),
    "dev_23": ("Yellow hose connected to vessel port; physical state only", [], ["pressure"], ["air tank hose", "储气罐软管"], "P01 asks about unsupported/damaged/impact-exposed/inaccessible components; mere hose connection is not the question. No inference of illegality or permanence."),
}
ENUMS = ("ROUTABLE_COVERED", "IN_TABLE_BUT_ROUTING_GAP", "CHECKLIST_MISSING")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def audit():
    checks = checklist.load_checks()
    by_id = {x["id"]: x for x in checks}
    limit = inspect.signature(checklist.retrieve_checks).parameters["limit"].default
    def route(tags, objects):
        return [x["id"] for x in checklist.retrieve_checks(tags, objects)]
    worst = route(sorted(checklist.SCENES), [])
    rows = []
    for image_id, (fact, ids, tags, variants, note) in CASES.items():
        if any(cid not in by_id for cid in ids):
            raise ValueError(f"Target mapping stale: {image_id}")
        normal = route(tags, [variants[0]])
        en = route([], [variants[0]])
        zh = route([], [variants[1]])
        hit = lambda result: bool(ids) and set(ids) <= set(result)
        if not ids:
            kind = ENUMS[2]
        elif all(hit(x) for x in (normal, en, zh, worst)):
            kind = ENUMS[0]
        else:
            kind = ENUMS[1]
        rows.append(dict(image_id=image_id, fact=fact, check_ids=ids, classification=kind,
                         explicit_scene=hit(normal), en_object_only=hit(en),
                         zh_object_only=hit(zh), all_scenes=hit(worst), note=note))
    return dict(total=len(checks), limit=limit,
                generic=[c["id"] for c in checks if "general" in c["scenes"]],
                scenes=sorted(checklist.SCENES), object_hints=checklist.OBJECT_HINTS,
                catalog_scenes={c["id"]:c["scenes"] for c in checks},
                all_scene_routed=worst,
                all_scene_excluded=[c["id"] for c in checks if c["id"] not in worst],
                catalog_sha256=digest(Path(checklist.DEFAULT_CATALOG)),
                router_sha256=digest(Path(inspect.getfile(checklist))),
                rows=rows)

def render(report):
    counts = {e: sum(r["classification"] == e for r in report["rows"]) for e in ENUMS}
    gap = counts[ENUMS[1]] + counts[ENUMS[2]]
    lines = ["# v0 Static Checklist Coverage Audit", "",
             "No VLM/API calls. This is a deterministic source audit plus explicit semantic target mapping, not measured recall.",
             "",
             f"- Catalog: {report['total']} questions; route limit: {report['limit']}; always-on: {', '.join(report['generic'])}.",
             "- Scenes: " + ", ".join(report["scenes"]),
             "- Routing: intersect valid scene tags; add tags using case-insensitive substring matches over visible object strings; prepend all general questions; retain catalog order and truncate.",
             "- All-scenes routed: " + ", ".join(report["all_scene_routed"]),
             "- All-scenes excluded by cap: " + ", ".join(report["all_scene_excluded"]),
             "- Catalog SHA-256: " + report["catalog_sha256"],
             "- Router SHA-256: " + report["router_sha256"],
             "", "## Object keyword inventory", "",
             "| Scene | Literal keywords |", "|---|---|"]
    lines += [f"| {s} | {', '.join(words)} |" for s, words in report["object_hints"].items()]
    lines += ["", "## Checklist scene mapping", "", "| Check ID | Scene tags |", "|---|---|"]
    lines += [f"| {cid} | {', '.join(tags)} |" for cid, tags in report["catalog_scenes"].items()]
    lines += ["", "## Target coverage and route probes", "",
              "Probe columns: explicit scene + canonical object / English object only / Chinese object only / all valid scenes (cap stress). YES means all mapped IDs survive; '-' means no target mapping. This tests plausible strings, not actual model outputs.",
              "",
              "| image_id | Target fact | Check IDs | Scene / EN / ZH / cap | Classification | Rationale |",
              "|---|---|---|---|---|---|"]
    for r in report["rows"]:
        probes = " / ".join(("YES" if r[k] else "NO") if r["check_ids"] else "-" for k in
                            ("explicit_scene", "en_object_only", "zh_object_only", "all_scenes"))
        lines.append(f"| {r['image_id']} | {r['fact']} | {', '.join(r['check_ids']) or 'MISSING'} | {probes} | {r['classification']} | {r['note']} |")
    lines += ["", "## Structural ceiling (nine targets)", ""]
    lines += [f"- {k}: {v}/9 ({v/9:.1%})" for k, v in counts.items()]
    lines += [f"- Potential structural guided-coverage shortfall: {gap}/9 ({gap/9:.1%}); includes completely absent questions and fragile routing, not an observed false-negative rate.",
              "- A target mapped to any relevant explicit question is in-table; dev_13 is only partially covered (vegetation, not fencing). Full-fact coverage is therefore weaker than this coarse binary split.",
              "- Open remains independent and can recover targets; no claim that a missing question makes a miss inevitable.",
              "- dev_08 and dev_23 are physical-state targets only, not proof of a mandatory cage or an unlawful hose.",
              "- Re-run and re-review semantic mappings after any production checklist change.", ""]
    return "\n".join(lines)

def main():
    report = audit()
    out = ROOT / "eval" / "reports" / "v0_static_coverage_audit.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(report), encoding="utf-8")
    for row in report["rows"]:
        print(row["image_id"], ",".join(row["check_ids"]) or "MISSING", row["classification"])
    print("Report:", out.name)

if __name__ == "__main__":
    main()
