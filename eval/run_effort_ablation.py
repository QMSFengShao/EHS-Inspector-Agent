"""Single-variable Responses effort ablation, V0 images only; offline by default."""
from __future__ import annotations
import argparse,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from eval.v0_tools import (read_v0,manifest_inputs,private_path,add_remote_args,actual_provider,validate_effort,
                           effort_override,verify_payload_offline,stamp,counts,latest_rows,BASELINE,PROD_HASH)
from eval.run_eval import provider_info,execute
IDS=("dev_01","dev_05","dev_11","dev_12")

def core(r):
    # Compare state by target check, not infer correctness.
    return ",".join(g["check_id"]+":"+g["status"] for g in r.get("guided_results",[]) if g["check_id"] in r.get("expected_check_ids",[])) or "none"

def compare_rows(baseline,results,ids=IDS):
    base={r["image_id"]:r for r in baseline}
    out=[]
    for key in ids:
        a=base[key];b=results.get(key)
        ca=counts(a)
        cb=counts(b) if b else None
        out.append({"image_id":key,"baseline_sec":a["latency_sec"],"trial_sec":b["latency_sec"] if b else None,
                    "baseline_http":a["api_calls"],"trial_http":b["api_calls"] if b else None,
                    "baseline_counts":ca,"trial_counts":cb,"baseline_core":core(a),"trial_core":core(b) if b else "NOT_RUN",
                    "trial_error":b["error"] if b else "NOT_RUN"})
    return out

def write_comparison(path,baseline,results,ids,effort):
    lines=["# Effort 单变量试验（私有）","",
           f"请求体试验档位：{effort}；基线：max。非 max 参数的上游支持与实际执行语义未由源码验证。",
           "相同生产代码、图片、提示词、请求协议、流式设置、超时、路由与批次参数；仅评测进程临时替换 reasoning 常量。状态变化不等于准确率变化；需人工复判。",
           "", "|ID|max 秒|试验秒|max POST|试验 POST|Open 前/后|Guided 前/后|异常 前/后|不足 前/后|未入镜 前/后|目标检查状态 前/后|错误|","|---|---:|---:|---:|---:|---|---|---|---|---|---|---|"]
    for r in compare_rows(baseline,results,ids):
        def n(x):return "NOT_RUN" if x is None else f"{x:.2f}" if isinstance(x,float) else str(x)
        def c(k):return f"{r['baseline_counts'][k]}/{r['trial_counts'][k] if r['trial_counts'] else 'NOT_RUN'}"
        lines.append("|"+"|".join([r["image_id"],n(r["baseline_sec"]),n(r["trial_sec"]),n(r["baseline_http"]),n(r["trial_http"]),
            *[c(k) for k in ("open","guided","abnormal_visible","insufficient_evidence","not_in_frame")],
            r["baseline_core"]+" / "+r["trial_core"],str(r["trial_error"] or "—")])+"|")
    path.write_text("\n".join(lines)+"\n",encoding="utf-8")

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--effort",required=True);p.add_argument("--images",default=",".join(IDS))
    p.add_argument("--baseline-jsonl",default=BASELINE);p.add_argument("--output")
    p.add_argument("--dry-run",action="store_true");p.add_argument("--resume",action="store_true");add_remote_args(p)
    a=p.parse_args(argv);ids=a.images.split(",")
    if not ids or len(set(ids))!=len(ids) or not set(ids)<=set(IDS):raise ValueError("Use only the 4 designated V0 images")
    if a.effort=="max":raise ValueError("Ablation requires a different trial effort")
    validate_effort(a.effort,a.allow_unverified_effort)
    if a.resume and not a.output:raise ValueError("--resume requires --output")
    baseline=read_v0(a.baseline_jsonl)
    rows,info=manifest_inputs(ids,baseline,dry_run=a.dry_run)
    path=private_path(a.output or f"eval/runs/effort_{a.effort}_{stamp()}.jsonl",suffix=".jsonl")
    payload=verify_payload_offline(a.effort)
    print("MOCK payload reasoning =",payload["reasoning"],"; upstream acceptance NOT verified")
    if a.dry_run:
        print(f"DRY RUN OK: {len(rows)} images; 0 API calls")
        return 0
    provider=actual_provider(a,baseline,a.effort)
    model_info=provider_info(provider,PROD_HASH)
    if {k:v for k,v in model_info.items() if k!="reasoning_effort"}!={k:v for k,v in baseline[0]["model_info"].items() if k!="reasoning_effort"}:
        raise ValueError("Non-effort settings differ from V0")
    from eval.common import load_manifest
    # Production infer_one / execute reused exactly; only runtime adapter constant changes.
    with effort_override(a.effort):
        rc=execute(rows,load_manifest(ROOT/"eval/ground_truth.json"),info,path,provider,model_info,resume=a.resume)
    comp=private_path(path.with_name(path.stem+"_comparison.md"),suffix=".md")
    write_comparison(comp,baseline,latest_rows(path),ids,a.effort)
    print("COMPARISON",comp.name)
    return rc
if __name__=="__main__":raise SystemExit(main())
