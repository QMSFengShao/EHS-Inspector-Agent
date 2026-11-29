"""Private extractive expert worksheet. No model calls; no automatic verdicts."""
from __future__ import annotations
import sys, argparse, csv, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from eval.v0_tools import BASELINE,read_v0,private_path,topics,overlap,normalized,similarity,candidate_text,TOPICS,load_manifest
HUMAN=("photo_target_observable","open_hit_target","guided_hit_target","guided_net_new_valid_findings","duplicate_findings_count","false_positive_count","expert_notes")
FIELDS=("image_id","slice","image_file","ground_truth_fact","open_compact","guided_compact","folded_guided_count","group_count","notes")+HUMAN
EXCEPTIONS={"dev_12":{"M01"},"dev_23":{"P01"}}

def keep_guided(r,g):
    if g["status"]=="abnormal_visible":return True
    if r["slice"]=="dev_observable_hazard":return g["check_id"] in EXCEPTIONS.get(r["image_id"],set())
    if r["slice"]=="dev_abstention":return g["status"]=="insufficient_evidence" and g["check_id"] in r["expected_check_ids"]
    return False

def extract(text,limit=85):
    # Extract beginning verbatim and explicitly flag omission. No paraphrased facts.
    s=re.sub(r"\s+"," ",str(text or "")).strip()
    if len(s)<=limit:return s
    prefix=s[:limit]
    at=max(prefix.rfind(x) for x in ("。","；","，",";"))
    return (prefix[:at+1] if at>=limit*.55 else prefix)+"…"

def describe(c):
    special=c.get("status")=="insufficient_evidence"
    fact=extract(c.get("visible_fact"),100 if special else 70)
    risk=extract(c.get("risk_candidate"),75 if special else 58)
    # Preserve all uncertainty in source; compact table points there. For insufficiency retain key uncertainty.
    u=extract(c.get("uncertainty"),85) if c.get("status")=="insufficient_evidence" else ""
    return f"见：{fact}；风险：{risk}"+(f"；限制：{u}" if u else "")

def primary_topic(c):
    # Topic blocks organize review, not deduplicate factual claims.
    for field in ("risk_candidate","visible_fact"):
        value=str(c.get(field,""))
        matches=[(m.start(),k) for k,p in TOPICS.items() if (m:=re.search(p,value))]
        if matches:return min(matches)[1]
    return "其他观察"

def groups(items):
    # Within one image/channel, group by primary theme or exact/high-text proxy.
    # Never discard a distinct factual/risk excerpt merely because it shares a theme.
    out=[]
    for tag,c in items:
        theme=primary_topic(c)
        match=next((g for g in out if primary_topic(g[0][1])==theme or any(overlap(c,v) for _,v in g)),None)
        if match is not None:match.append((tag,c))
        else:out.append([(tag,c)])
    return out

def summarize(items):
    result=[]
    for g in groups(items):
        descriptions={}
        for tag,c in g:
            desc=describe(c)
            key=normalized(desc)
            if key not in descriptions:descriptions[key]=([tag],desc)
            else:descriptions[key][0].append(tag)
        result.append("【"+primary_topic(g[0][1])+"】 "+" / ".join("["+"/".join(tags)+"] "+desc for tags,desc in descriptions.values()))
    return result

def make_rows(rs, image_files=None):
    image_files=image_files or {}
    rows=[];metrics={"raw_open":0,"raw_guided":0,"kept_guided":0,"folded_guided":0,"groups":0,"raw_chars":0,"compact_chars":0,"shared_topic":0}
    for r in rs:
        op=r["open_candidates"];gd=r["guided_results"];selected=[g for g in gd if keep_guided(r,g)]
        oi=[(f"O{i+1}",o) for i,o in enumerate(op)]
        gi=[(f"{g['check_id']}:{'A' if g['status']=='abnormal_visible' else g['status']}",g) for g in selected]
        # Group within channel. Cross-channel high-overlap notes are references, not dropped findings.
        oo=summarize(oi);gg=summarize(gi)
        links=[]
        for tag,g in gi:
            matches=[ot for ot,o in oi if overlap(g,o)]
            if matches:links.append(tag+"≈"+"/".join(matches))
        topic_links=[]
        for tag,g in gi:
            common=[ot for ot,o in oi if topics(g)&topics(o)]
            if common:topic_links.append(tag+"~"+"/".join(common))
        metrics["raw_open"]+=len(op);metrics["raw_guided"]+=len(gd);metrics["kept_guided"]+=len(selected);metrics["folded_guided"]+=len(gd)-len(selected)
        metrics["groups"]+=len(oo)+len(gg)
        metrics["raw_chars"]+=sum(len(candidate_text(c))+len(str(c.get("uncertainty","")))+sum(len(x) for x in c.get("on_site_checks",[])) for c in op+gd)
        metrics["compact_chars"]+=sum(len(x) for x in oo+gg)
        metrics["shared_topic"]+=len(topic_links)
        notes=f"折叠 Guided {len(gd)-len(selected)} 条；省略号表示原文截取，不代表完整事实。A=abnormal_visible。"
        if links:notes+=" 高文本重合（待复核）："+"；".join(links)+"。"
        if topic_links:notes+=" 主题重合（非等价）："+"；".join(topic_links)+"。"
        if r["image_id"]=="dev_06":notes+=" 目标急停无专门检查ID；Open核查事项中有急停设置与功能建议，需查看原文。"
        rows.append(dict(image_id=r["image_id"],slice=r["slice"],image_file=image_files.get(r["image_id"],""),ground_truth_fact=r["ground_truth_fact"],open_compact="\n".join(oo),guided_compact="\n".join(gg),folded_guided_count=len(gd)-len(selected),group_count=len(oo)+len(gg),notes=notes,**dict.fromkeys(HUMAN,"")))
    return rows,metrics

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--baseline-jsonl",default=BASELINE);p.add_argument("--force",action="store_true");a=p.parse_args()
    rs=read_v0(a.baseline_jsonl)
    image_files={r["image_id"]:r["file"] for r in load_manifest(ROOT/"eval/ground_truth.json")}
    rows,m=make_rows(rs,image_files)
    cp=private_path("eval/runs/v0_compact_expert_review.csv",suffix=".csv")
    mp=private_path("eval/runs/v0_compact_expert_review.md",suffix=".md")
    cp.parent.mkdir(parents=True,exist_ok=True)
    if cp.exists() and not a.force:
        with cp.open(encoding="utf-8-sig",newline="") as f:
            if any(any(r.get(k,"").strip() for k in HUMAN) for r in csv.DictReader(f)):
                raise ValueError("Existing expert answers; do not overwrite without --force")
    with cp.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
    L=["# V0 精简专家复判（私有）","", "仅评价图片中可观察的目标与候选；预设物理事实是待核实标签，非现场合规结论。预计15–20分钟只是目标，未实测。",
       "先看原图，再读两通道要点。截取文本不替代原始日志；歧义请回查 v0_baseline_20261128.jsonl。同主题候选分组显示，各候选编号保留；仅完全一致的摘录合并，主题重合并非同一隐患。复核时按实际事实判断。",
       "选项：photo_target_observable = YES / NO / UNCLEAR；open_hit_target / guided_hit_target = HIT / PARTIAL / MISS / ABSTAIN_OK / HALLUCINATED。整数列只统计确认后的独立有效新增、重复或误报，未判断留空。",""]
    for r in rows:
        L.extend([f"## {r['image_id']} — {r['slice']}",f"原图：[查看]({'../private_images/'+r['image_file']})",f"预设目标：{r['ground_truth_fact']}","","**Open**"]+
                 ["- "+x for x in r["open_compact"].splitlines()]+["","**Guided（过滤后）**"]+
                 ["- "+x for x in r["guided_compact"].splitlines()]+["",r["notes"],"",
                 "- 可观察： [ ] YES  [ ] NO  [ ] UNCLEAR",
                 "- Open： [ ] HIT  [ ] PARTIAL  [ ] MISS  [ ] ABSTAIN_OK  [ ] HALLUCINATED",
                 "- Guided： [ ] HIT  [ ] PARTIAL  [ ] MISS  [ ] ABSTAIN_OK  [ ] HALLUCINATED",
                 "- Guided 独立有效新增：___；重复：___；误报：___；备注：___",""])
    mp.write_text("\n".join(L),encoding="utf-8")
    print("REVIEW_STATS",m,"units",len(rows),"0 API calls")
if __name__=="__main__":main()
