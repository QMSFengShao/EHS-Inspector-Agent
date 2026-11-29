"""Offline utilities for the V0 follow-up; no network at import or preflight."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from eval.common import canonical, sha, load_manifest, source_fingerprint, latest_rows, append_row
BASELINE = "eval/runs/v0_baseline_20261128.jsonl"
V0_HASH = "66d114b7270fa240c7fe24723cde2e28cd0ffaa8662266bd3509f5c54f840bf7"
PROD_HASH = "3da7a70a4fcdf3c935aa2aaab69e3ac0727abed904a4440482e01f8d842ff239"
DEV_IDS = ("dev_01","dev_05","dev_07","dev_08","dev_09","dev_12","dev_13","dev_16","dev_23","dev_06","dev_10","dev_11","dev_17")
TEXT_FIELDS = ("visible_fact","risk_candidate","uncertainty","on_site_checks")
# Narrow deterministic lexical proxy, not a semantic truth judge.
TOPICS = {
    "通行遮挡": r"(?:门洞|出入口|通道|通行|疏散|净空).{0,25}(?:阻|遮|占|横|碰|受限)|(?:阻|遮|占|横跨|碰撞).{0,25}(?:门洞|出入口|通道|通行|疏散)",
    "机械夹卷": r"夹卷|卷入|夹点|夹挤|夹伤|滚筒.{0,20}防护|运动部件.{0,20}防护",
    "地面绊滑": r"绊倒|绊脚|滑倒|滑绊|踏步.{0,12}损坏",
    "孔洞临边坠落": r"盖板|踏空|临边|坠落|跌入|跌向",
    "高处落物": r"坠物|落物|防坠网|接料板|物件坠|落料.{0,12}伤",
    "接地跨接": r"接地|等电位|跨接",
    "触电短路": r"触电|电弧|短路|带电",
    "植被环境": r"杂草|草丛|植被|草木",
    "物料粉尘": r"扬尘|粉尘|粉料|吸入",
    "堆放倾倒": r"堆垛|堆料.{0,10}倾倒|堆体|堆物.{0,10}滑落|堆石.{0,10}滚",
    "车辆碰撞": r"叉车|人车碰撞|车辆碰撞",
    "腐蚀": r"锈蚀|锈迹|腐蚀",
    "软管管线": r"软管|柔性管|管线.{0,10}接头",
    "梯扶手": r"扶手|抓握|护笼|踢脚板",
    "急停": r"急停|拉绳",
    "警示隔离": r"警示|隔离栏|围挡|围栏",
}
def private_path(path, *, root=ROOT, suffix=None):
    base=(root/"eval/runs").resolve()
    p=Path(path)
    p=(p if p.is_absolute() else root/p).resolve()
    if not p.is_relative_to(base) or not base.is_relative_to(root.resolve()):
        raise ValueError("Private output must be under eval/runs")
    if suffix and p.suffix.lower()!=suffix:
        raise ValueError("Unexpected private file extension")
    rel=p.relative_to(root.resolve()).as_posix()
    if subprocess.run(["git","check-ignore","-q","--",rel],cwd=root).returncode!=0:
        raise ValueError("Private output is not ignored by Git")
    return p

def read_v0(path=BASELINE, *, root=ROOT, verify=True):
    p=Path(path)
    p=p if p.is_absolute() else root/p
    raw=p.read_bytes()
    if verify and sha(raw)!=V0_HASH:
        raise ValueError("V0 baseline SHA256 mismatch")
    rs=list(latest_rows(p).values())
    if verify:
        if {r["image_id"] for r in rs}!=set(DEV_IDS) or len(rs)!=13:
            raise ValueError("Unexpected V0 sample IDs")
        if any(r["model_info"]["production_sha256"]!=PROD_HASH or r["error"] is not None for r in rs):
            raise ValueError("V0 fingerprint or result mismatch")
        if source_fingerprint(root)!=PROD_HASH:
            raise ValueError("Current production fingerprint differs from V0")
    return rs

def strings(candidate):
    for k in TEXT_FIELDS:
        v=candidate.get(k)
        for x in (v if isinstance(v,list) else [v]):
            if isinstance(x,str): yield x

def candidate_text(c):
    return " ".join(str(c.get(k,"")) for k in ("visible_fact","risk_candidate"))

def topics(c):
    s=candidate_text(c)
    return {k for k,p in TOPICS.items() if re.search(p,s)}

def normalized(s):
    return re.sub(r"[\W_]+","",s,flags=re.UNICODE).lower()

def bigrams(s):
    s=normalized(s)
    return {s[i:i+2] for i in range(len(s)-1)}

def similarity(a,b):
    x,y=bigrams(a),bigrams(b)
    return len(x&y)/len(x|y) if x|y else 0.0

def overlap(a,b):
    """Exact text or high-similarity fact+risk; theme overlap is a separate proxy."""
    s,t=candidate_text(a),candidate_text(b)
    return bool(normalized(s)) and (normalized(s)==normalized(t) or
        (similarity(s,t)>=.48 and bool(topics(a)&topics(b))))

def counts(r):
    states=Counter(g["status"] for g in r.get("guided_results",[]))
    return {"open":len(r.get("open_candidates",[])), "guided":sum(states.values()),
            "abnormal_visible":states["abnormal_visible"],
            "insufficient_evidence":states["insufficient_evidence"],
            "not_in_frame":states["not_in_frame"],
            "no_abnormality_visible":states["no_abnormality_visible"]}

def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")

def manifest_inputs(ids, baseline, *, dry_run=True, root=ROOT):
    from eval.run_eval import inspect_inputs
    rows=load_manifest(root/"eval/ground_truth.json")
    by={r["image_id"]:r for r in rows}
    if len(set(ids))!=len(ids) or any(i not in by for i in ids):
        raise ValueError("Unknown or duplicate image IDs")
    chosen=[by[i] for i in ids]
    info=inspect_inputs(chosen, root=root, dry_run=dry_run)
    b={r["image_id"]:r for r in baseline}
    for row in chosen:
        i=row["image_id"]
        if i not in b or info[i]["original_sha256"]!=b[i]["original_image_sha256"] or info[i]["processed_sha256"]!=b[i]["processed_image_sha256"]:
            raise ValueError(f"{i}: input differs from V0")
        if sha(canonical(row).encode("utf-8"))!=b[i]["manifest_record_sha256"]:
            raise ValueError(f"{i}: truth manifest changed")
    return chosen,info

def add_remote_args(parser):
    parser.add_argument("--allow-remote",action="store_true",help="Explicit authorization to send these images; never implied by dry-run")
    parser.add_argument("--env-file",type=Path,help="Existing private operator .env; not copied or printed")
    parser.add_argument("--allow-unverified-effort",action="store_true",help="Explicitly acknowledge non-max level is NOT verified by this repository/provider")

def validate_effort(effort, allow_unverified=False):
    # Repository only guarantees max. These are trial tokens, not supported enums.
    if effort not in {"max","xhigh","high","medium","low","minimal","none"}:
        raise ValueError("Not an allowed experimental effort token")
    if effort!="max" and not allow_unverified:
        raise ValueError("Non-max level unverified: pass --allow-unverified-effort")

def actual_provider(args, baseline, effort, root=ROOT):
    if not args.allow_remote:
        raise ValueError("Real experiment requires --allow-remote")
    validate_effort(effort,args.allow_unverified_effort)
    from dotenv import load_dotenv
    from demo_server.inference import get_provider_settings
    from eval.run_eval import provider_info
    load_dotenv(args.env_file or root/".env",override=False)
    p=get_provider_settings()
    info=provider_info(p,source_fingerprint(root))
    if info!=baseline[0]["model_info"]:
        raise ValueError("Provider/config differs from V0; refuse non-comparable run")
    if p.get("api_type")!="responses":
        raise ValueError("Only Responses V0 client supported")
    return {**p,"reasoning_effort":effort}

@contextmanager
def effort_override(effort):
    from demo_server import responses_adapter as adapter
    if adapter.FIXED_REASONING_EFFORT!="max":
        raise ValueError("Unexpected production effort constant")
    # Process-scoped evaluation only, no source edits; no concurrency.
    with patch.object(adapter,"FIXED_REASONING_EFFORT",effort):
        yield

@contextmanager
def run_lock(path):
    import os
    path.parent.mkdir(parents=True,exist_ok=True)
    lock=path.with_name(path.name+".lock")
    with lock.open("x",encoding="ascii") as f:
        f.write(str(os.getpid()))
    try: yield
    finally: lock.unlink(missing_ok=True)

def verify_payload_offline(effort):
    """Exercise production payload builder with hard-blocked network."""
    import requests
    from demo_server import responses_adapter as adapter
    from unittest.mock import Mock
    fake=Mock(status_code=200)
    captured=[]
    def record(session, method, url, *args, **kwargs):
        captured.append(kwargs["json"])
        return fake
    provider={"model":"offline-model","key":"offline-key","endpoint":"https://invalid.example/responses",
              "proxy_mode":"direct","stream_responses":True,"reasoning_effort":effort}
    with effort_override(effort),patch.object(requests.sessions.Session,"request",record),patch.object(adapter,"_consume_response",return_value='{"offline":true}'):
        out=adapter.post_responses(provider,"offline", [{"type":"text","text":"offline"}],stage="open",language="zh")
    if out!={"offline":True} or len(captured)!=1 or captured[0]["reasoning"]!={"effort":effort}:
        raise ValueError("Offline payload effort verification failed")
    return captured[0]
