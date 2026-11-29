"""Deterministic OOD candidate selection, never installs labels into the baseline."""
from __future__ import annotations
import argparse,collections,json,random,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from eval.v0_tools import private_path,sha
# Exact index inspected. These pages passed preliminary thumbnail screening for
# visible object/state, no obvious answer watermark or red/green annotations.
# This is a deliberately conservative pool, not expert-certified ground truth.
VISIBLE_CANDIDATE_PAGES={32,40,43,49,62,73}
# Page 54 removed after higher-resolution review: the roller/track relation is ambiguous.
EXCLUDED_SMOKE_PAGE=36

def default_index():
    return ROOT.parent/"EHS Agent"/"\u8bad\u7ec3\u6750\u6599"/"\u4f4e\u76f8\u5173\u6027_\u65bd\u5de5\u5347\u964d\u673a\u6b63\u53cd\u4f8b"/"pair_index.json"

def validate_index(index_path):
    root=index_path.parent.resolve()
    data=json.loads(index_path.read_text(encoding="utf-8-sig"))
    rows=data["images"];pairs=collections.defaultdict(list);hashes=set()
    for r in rows:
        rel=Path(r["file"])
        p=(root/rel).resolve()
        if rel.is_absolute() or not p.is_relative_to(root) or not p.is_file():
            raise ValueError("Unsafe/missing image path")
        digest=sha(p.read_bytes())
        if digest!=r["sha256"]:raise ValueError("Atlas image hash mismatch")
        if r["label"] not in {"positive","negative"}:raise ValueError("Unknown atlas label")
        if r["pair_id"]!=f"lift_p{r['pdf_page']:03d}":raise ValueError("Unexpected page/pair mapping")
        pairs[r["pair_id"]].append(r);hashes.add(digest)
    return rows,pairs

def candidate_pairs(rows, eligible_pages=VISIBLE_CANDIDATE_PAGES):
    by=collections.defaultdict(list);blocked_hashes={r["sha256"] for r in rows if r["pdf_page"]==EXCLUDED_SMOKE_PAGE}
    for r in rows:by[r["pair_id"]].append(r)
    out=[]
    for key,group in sorted(by.items()):
        pages={r["pdf_page"] for r in group}
        if len(pages)!=1 or EXCLUDED_SMOKE_PAGE in pages or not pages<=eligible_pages:continue
        if collections.Counter(r["label"] for r in group)!={"negative":1,"positive":1}:continue
        if len({r["sha256"] for r in group})!=2 or any(r["sha256"] in blocked_hashes for r in group):continue
        if any(r.get("single_photo_observable") is False or r.get("review_status") in {"REJECTED","NOT_OBSERVABLE"} or r.get("answer_overlay") is True for r in group):continue
        out.append((key,sorted(group,key=lambda r:r["label"])))
    return out

def select(rows,seed=42,n=5,eligible_pages=VISIBLE_CANDIDATE_PAGES):
    pairs=candidate_pairs(rows,eligible_pages)
    if len(pairs)<n:raise ValueError("Insufficient candidate pairs")
    rng=random.Random(seed)
    ordered=list(pairs);rng.shuffle(ordered)
    chosen=[];seen=set()
    for key,group in ordered:
        hs={r["sha256"] for r in group}
        if seen&hs:continue
        chosen.append((key,group));seen|=hs
        if len(chosen)==n:break
    if len(chosen)!=n:raise ValueError("Insufficient distinct image hashes")
    return sorted(chosen)

def make_fragment(chosen,seed,pool_count):
    images=[]
    for k,(pair,group) in enumerate(chosen,1):
        for r in group:
            neg=r["label"]=="negative"
            images.append({"image_id":f"ood_{k if neg else k+5:02d}","slice":"online_ood_stress",
                           "pair_id":pair,"pdf_page":r["pdf_page"],"atlas_label":r["label"],"source_file":r["file"],
                           "sha256":r["sha256"],"source_target_unverified":r["source_hazard_description"],
                           "candidate_is_hazard":neg,"review_status":"NOT_REVIEWED",
                           "review_photo_observable":None,"review_answer_overlay_free":None,
                           "review_target_fact":None,"review_expert":None,"review_notes":None})
    return {"seed":seed,"pool_pairs":pool_count,"excluded_smoke_page":EXCLUDED_SMOKE_PAGE,
            "status":"CANDIDATES_ONLY_NOT_BASELINE_READY","related_pair_slots_pending":4,
            "note":"Source labels describe the specific atlas target, not whole-image safety. Preliminary thumbnail and larger-detail screen only; expert must confirm original pixels, no answer marks, and single-photo observability before importing. No images copied and no ground truth changed.",
            "images":sorted(images,key=lambda r:r["image_id"])}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--index",type=Path,default=default_index())
    p.add_argument("--seed",type=int,default=42);p.add_argument("--output",default="eval/runs/sampled_ood_10.json");p.add_argument("--dry-run",action="store_true")
    a=p.parse_args(argv);rows,pairs=validate_index(a.index)
    if len(rows)!=77 or len(pairs)!=36 or collections.Counter(r["label"] for r in rows)!={"negative":40,"positive":37}:
        raise ValueError("Expected exact 77-image / 36-pair atlas reserve")
    eligible=candidate_pairs(rows);chosen=select(rows,a.seed)
    out=make_fragment(chosen,a.seed,len(eligible))
    path=private_path(a.output,suffix=".json")
    if not a.dry_run:
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists():
            old=json.loads(path.read_text(encoding="utf-8"))
            if old!=out:raise ValueError("Existing selection differs; use a separate output, preserve expert review")
        else:path.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("INDEX verified:",len(rows),"images",len(pairs),"pairs; eligible",len(eligible))
    print("SELECTED",[(k,g[0]["pdf_page"]) for k,g in chosen],"10 images; 5/5; pending review; 0 API calls")
    return 0
if __name__=="__main__":raise SystemExit(main())
