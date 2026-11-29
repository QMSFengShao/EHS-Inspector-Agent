"""V0 offline forensic report; public output contains only aggregates and IDs."""
from __future__ import annotations
import sys, argparse, ast, re, statistics as st
from pathlib import Path
from collections import Counter, defaultdict
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from eval.v0_tools import BASELINE,V0_HASH,PROD_HASH,read_v0,counts,strings,topics,overlap,similarity,candidate_text

KEYWORDS=("应急释放","应急推杆","防误操作","固定支撑","推杆","防火间距","10米","10m","应急释放机构","不能仅凭照片","若","可能","画面外","待核实","未见人员","安全程序","功能测试","擅自拆")
def keyword_audit(rs):
    result={}
    for key in KEYWORDS:
        by={}
        for ch,field in (("Open","open_candidates"),("Guided","guided_results")):
            n=0; ids=set(); items=0
            for r in rs:
                for c in r[field]:
                    k=sum(s.lower().count(key.lower()) for s in strings(c))
                    if k:
                        n+=k;items+=1;ids.add(r["image_id"])
            by[ch]={"occurrences":n,"items":items,"ids":sorted(ids)}
        result[key]=by
    return result

def stage_stats(rs):
    calls=Counter(); nchecks=Counter(); timing=defaultdict(list); missing=Counter(); extra=0
    for r in rs:
        batches=Counter()
        extra+=r["api_calls"]-r["stage_calls"]
        for trace in r["stage_trace"]:
            stage=trace["stage"]
            batches[stage]+=1
            name=f"guided_{batches[stage]}" if stage=="guided" else stage
            calls[name]+=1
            if stage=="guided":
                nchecks[name]+=len(trace.get("output",{}).get("results",[]))
            # Only directly recorded duration (explicit seconds), never inferred.
            t=trace.get("latency_sec")
            if isinstance(t,(int,float)) and not isinstance(t,bool) and t>=0:
                timing[name].append(t)
            else:missing[name]+=1
    return calls,nchecks,timing,missing,extra

def channel_stats(rs):
    totals=Counter(); checks=defaultdict(Counter); rows=[]; slices=defaultdict(Counter)
    for r in rs:
        c=counts(r); op=r["open_candidates"]; gd=r["guided_results"]
        abnormal=[g for g in gd if g["status"]=="abnormal_visible"]
        t= set().union(*(topics(o) for o in op))
        overlap_theme=sum(bool(topics(g)&t) for g in abnormal)
        overlap_text=sum(any(overlap(g,o) for o in op) for g in abnormal)
        other_theme=sum(bool(topics(g)&set().union(*(topics(x) for x in abnormal[:j]))) for j,g in enumerate(abnormal))
        same_pairs=sum(overlap(a,b) for j,a in enumerate(abnormal) for b in abnormal[:j])
        c.update(theme_overlap=overlap_theme,text_overlap=overlap_text,guided_prior_theme=other_theme,guided_text_pairs=same_pairs)
        totals.update(c);slices[r["slice"]].update(c)
        rows.append((r["image_id"],c))
        for g in gd:checks[g["check_id"]][g["status"]]+=1
    return totals,checks,rows,slices

def source_locations(root=ROOT):
    specs={
       "demo_server/inference.py":("OPEN_CONTEXT","GUIDED_CONTEXT","run_demo"),
       "ehs_harness/agent.py":("OPEN_PROMPT","GUIDED_PROMPT"),
       "ehs_harness/inspection_hard_rules.py":("LOCAL_MODEL_RULES","FIRE_SPACING_RULE","model_rules_for_request","enforce_on_guided_results"),
       "demo_server/responses_adapter.py":("FIXED_REASONING_EFFORT","post_responses"),
       "demo_server/providers.py":("default_provider",),
       "eval/run_eval.py":("infer_one",)
    }
    result=[]
    for name,names in specs.items():
        path=root/name
        src=path.read_text(encoding="utf-8")
        for node in ast.parse(src).body:
            keys=[t.id for t in node.targets if isinstance(t,ast.Name)] if isinstance(node,ast.Assign) else [getattr(node,"name","")]
            for key in keys:
                if key in names:
                    result.append((name,key,node.lineno,node.end_lineno))
    return result

def make_report(rs,root=ROOT):
    latency=[r["latency_sec"] for r in rs]; http=sum(r["api_calls"] for r in rs); stage=sum(r["stage_calls"] for r in rs)
    calls,nchecks,times,missing,extra=stage_stats(rs)
    total,checks,rows,slices=channel_stats(rs)
    L=["# V0 日志深度归因（脱敏，零 API）","",
       f"- 日志 SHA-256: {V0_HASH}",f"- 生产指纹: {PROD_HASH}",
       f"- 样本: {len(rs)}；失败: {sum(r['error'] is not None for r in rs)}。",
       "- 只读日志/源码；不含原始场景文本、企业/人员身份、绝对路径、密钥或图像；未执行模型请求。",
       "- 模型和真值尚未完成专家复判；以下词法统计不是准确率、误报率或真实有效增量。",
       "", "## 1. 耗时和请求",
       f"总耗时 {sum(latency):.2f}s；均值 {st.mean(latency):.2f}s；中位数 {st.median(latency):.2f}s；最大 {max(latency):.2f}s；最小 {min(latency):.2f}s。",
       f"HTTP POST 尝试 {http} 次，阶段调用 {stage} 次，差额 {extra} 次（若为零，未观察到额外 POST；不能证明重试耗时为零或上游无重试）。",
       "", "|阶段|调用数|占全部阶段调用|检查结果数|逐阶段耗时均值/中位/最大|耗时占比|","|---|---:|---:|---:|---|---|"]
    order=["scene","open"]+sorted(k for k in calls if k.startswith("guided_"))+sorted(set(calls)-{"scene","open"}-{k for k in calls if k.startswith("guided_")})
    for k in order:
        if k not in calls:continue
        vals=times[k]
        t=f"{st.mean(vals):.2f}/{st.median(vals):.2f}/{max(vals):.2f}s（{len(vals)}条）" if vals else "未记录"
        share=f"{sum(vals)/sum(latency):.2%}" if vals and not missing[k] and sum(latency)>0 else "不可计算"
        L.append(f"|{k}|{calls[k]}|{calls[k]/stage:.2%}|{nchecks[k]}|{t}|{share}|")
    guided=sum(v for k,v in calls.items() if k.startswith("guided_"))
    L.extend([f"|Guided 合计|{guided}|{guided/stage:.2%}|{total['guided']}|未记录（V0）|不可计算|",
              f"|额外 POST 差额|{extra}|—|—|未记录|不可计算|","",
              "V0 stage_trace 仅有 stage + output/error；event_trace 记录阶段及 progress 次序，无起止时间戳。无法拆解场景、开放、各批次、网络、解析、退避、预处理的真实耗时。请求占比不是时间占比。建议只在未来 eval observer 中对 _post_stage 和 Session.request 使用 time.monotonic_ns()，记录 stage/batch/attempt/start/end/status，异常 finally 记录；流式读取结束才作为阶段结束，HTTP 返回响应头不能当作完整下载；另记录整图边界。保持原调用参数、顺序、返回值及重试行为不变。当前未应用任何埋点补丁。",
              "", "## 2. 通道体量与重叠",
              "|ID|Open|Guided|异常|证据不足|未入镜|无异常|异常与Open主题重叠|异常与Open高文本重叠|异常与前序Guided主题重叠|",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"])
    keys=("open","guided","abnormal_visible","insufficient_evidence","not_in_frame","no_abnormality_visible","theme_overlap","text_overlap","guided_prior_theme")
    for i,c in rows+[("合计",total)]:
        L.append("|"+i+"|"+"|".join(str(c[k]) for k in keys)+"|")
    L.extend(["",f"主题代理重叠：{total['theme_overlap']}/{total['abnormal_visible']} 条 Guided 异常与同图 Open 至少共享一个主题；高文本代理重叠：{total['text_overlap']}/{total['abnormal_visible']}；Guided 异常与前序异常主题重叠 {total['guided_prior_theme']} 条、高文本重叠配对 {total['guided_text_pairs']} 对。",
       "定义：对 visible_fact + risk_candidate 做固定中文主题正则匹配；共享主题不代表同一隐患。高文本代理为去标点精确相同或字符二元组 Jaccard>=0.48 且共享主题。非重叠不等于有效新增。主题词典在 eval/v0_tools.py；不自动判误报或语义去重真值。","",
       "|Check ID（按异常降序）|异常|证据不足|未入镜|无异常|总数|","|---|---:|---:|---:|---:|---:|"])
    for k,c in sorted(checks.items(),key=lambda x:(-x[1]["abnormal_visible"],-x[1]["insufficient_evidence"],x[0])):
        L.append(f"|{k}|{c['abnormal_visible']}|{c['insufficient_evidence']}|{c['not_in_frame']}|{c['no_abnormality_visible']}|{sum(c.values())}|")
    L.append("\n证据不足频次 Top 5："+ "；".join(f"{k}={c['insufficient_evidence']}" for k,c in sorted(checks.items(),key=lambda x:(-x[1]["insufficient_evidence"],x[0]))[:5])+"。低价值只是待复核假设；证据不足有时正是所需输出。")
    L.extend(["","## 3. Prompt Bleed 词法审计","按最终 Open/Guided 四个文本字段（含核查事项列表）逐字匹配，按候选及图像计数；不重复统计 stage_trace/production_result 的镜像字段。词项可嵌套（例如应急推杆与推杆），不相加。命中表示存在措辞，不代表该场景一定无关。","",
              "|关键词|Open 次数/条目/图ID|Guided 次数/条目/图ID|","|---|---|---|"])
    for k,by in keyword_audit(rs).items():
        def cell(x):return f"{x['occurrences']}/{x['items']}/"+(",".join(x["ids"]) or "—")
        L.append(f"|{k}|{cell(by['Open'])}|{cell(by['Guided'])}|")
    L.extend(["","### 只读源码定位（行号由 AST 计算）","|文件|常量或函数|行范围|","|---|---|---|"])
    for p,n,a,b in source_locations(root):L.append(f"|{p}|{n}|{a}–{b}|")
    L.extend(["","因果线索：demo_server/inference.py 的 OPEN_CONTEXT 与 GUIDED_CONTEXT 无条件拼接到全部对应视觉请求（run_demo 中 Open 与每个 Guided batch）；前者含 emergency release / anti-misoperation / protective mechanism，后者重复同一概念。ehs_harness/agent.py 的 OPEN_PROMPT/GUIDED_PROMPT 本身强调门、横杆、通道空间关系。固定支撑等中文表述可能是模型对该上下文的展开，并非精确中文常量。LOCAL_MODEL_RULES 与 model_rules_for_request 在 Guided 中全局注入防火间距规则；若日志无命中，则只证明没有观察到该词泄漏，不能证明其完全无影响。未经消融不得断言因果。","",
              "## 4. 切片级初筛",
              "|切片|样本|Open|Guided|异常|证据不足|未入镜|异常主题重叠|高文本重叠|","|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
    for k,c in slices.items():
        L.append(f"|{k}|{sum(r['slice']==k for r in rs)}|{c['open']}|{c['guided']}|{c['abnormal_visible']}|{c['insufficient_evidence']}|{c['not_in_frame']}|{c['theme_overlap']}|{c['text_overlap']}|")
    L.extend(["","本报告不把候选体量、主题重合或状态直接转换为准确率。请在私有精简专家表复核目标可观察性、命中、真正新增、重复和误报。",""])
    return "\n".join(L)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--baseline-jsonl",default=BASELINE);a=p.parse_args()
    rs=read_v0(a.baseline_jsonl); out=ROOT/"eval/reports/v0_log_autopsy.md";out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(make_report(rs),encoding="utf-8")
    print("WROTE eval/reports/v0_log_autopsy.md; 0 API calls")
if __name__=="__main__":main()
