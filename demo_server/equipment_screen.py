"""Risk-screening for nationally listed obsolete/forbidden technology.

No photograph, age, or substring match proves a ban. Always resolve the
catalog's restriction type, operating context, exception, and phase-in period.
The inventory covers only two MEM dangerous-chemical catalogs, not all
industry-specific government bans.
"""
from __future__ import annotations
from pathlib import Path
from functools import lru_cache
from datetime import date
import json
import re
import unicodedata

CATALOG=Path(__file__).resolve().parents[1]/"docs"/"equipment_watchlist_v051.json"

@lru_cache(maxsize=1)
def _entries():
    data=json.loads(CATALOG.read_text(encoding="utf-8-sig"))
    items=data.get("entries",[])
    if not isinstance(items,list) or len(items)<2:
        raise RuntimeError("装备淘汰目录缺失或不完整")
    return items

def _norm(s):
    s=unicodedata.normalize("NFKC",str(s or "")).lower()
    s=re.sub(r"[\s，。、()（）\"'‘’“”·:：\-]", "", s)
    return s[:2000]

def _bounded(value,field,limit=250):
    if not isinstance(value,str) or len(value)>limit:
        raise ValueError(field+"应为限定长度的文本")
    return value.strip()

def screen_equipment(payload:dict)->dict:
    if not isinstance(payload,dict):
        raise ValueError("equipment input should be a JSON object")
    name=_bounded(payload.get("equipment_name",""),"设备名称")
    model=_bounded(payload.get("model",""),"设备型号",limit=140)
    process=_bounded(payload.get("process",""),"使用工艺")
    material=_bounded(payload.get("material",""),"接触物料")
    notes=_bounded(payload.get("notes",""),"使用说明",limit=700)
    if not any((name,model,process,material,notes)):
        raise ValueError("请至少输入设备名称、型号或生产工艺")
    on_date=str(payload.get("inspection_date") or date.today().isoformat())
    try:date.fromisoformat(on_date)
    except ValueError:raise ValueError("检查日期格式错误") from None
    combined=_norm(" ".join((name,model,process,material,notes)))
    matches=[]
    for row in _entries():
        canonical=_norm(row["name"])
        aliases=[_norm(x) for x in row.get("aliases",[])]
        matched=[]
        if canonical and canonical in combined:
            matched.append("目录完整名称")
        for alias in aliases:
            if alias and len(alias)>=4 and alias in combined:
                matched.append(alias)
        if not matched:continue
        identity_verified=(payload.get("asset_identity_verified") is True)
        scope_verified=(payload.get("catalog_scope_verified") is True)
        manual_match=(payload.get("official_item_reviewed") is True)
        # Model reading a nameplate may be incorrect. Manual confirmation
        # and scope review are required even if there is an exact term match.
        if identity_verified and scope_verified and manual_match:
            state=("PROHIBITION_REVIEW_CANDIDATE" if row["catalog_status"]=="禁止"
                   else "RESTRICTION_REVIEW_CANDIDATE")
        else:
            state="POSSIBLE_CATALOG_HIT_NEEDS_IDENTIFICATION"
        matches.append({
            "catalog_item_id":row["id"],"catalog_name":row["name"],
            "item_type":row["kind"],"catalog_type":row["catalog_status"],
            "scope_and_exceptions":row["scope"],"matched_terms":list(dict.fromkeys(matched)),
            "match_status":state,"source_title":row["source_title"],
            "source_url":row["source_url"],"review_state":row["review_state"],
            "unverified_applicability":True,
            "questions":["核实设备铭牌、型号、设计用途和现状",
                         "核实工艺/接触物料是否属于目录规定的限制范围",
                         "核实在役/新扩建项目状态及目录整改截止时间",
                         "核实例外情形、替代工艺及当日现行国家/地方目录"],
            "table_cell_text":("预检发现疑似国家淘汰/限制目录设备，"
                               "待核实设备身份、适用范围和整改时限；"
                               "不得仅根据照片或设备年限认定违法。"),
        })
    return {
        "input":{"equipment_name":name,"model":model,"process":process,
                 "material":material,"notes":notes,"inspection_date":on_date},
        "catalog_scope":"危化品淘汰目录2020第一批+2024第二批（19条初批结构化）",
        "catalog_entries_count":len(_entries()),
        "coverage":"PARTIAL_NOT_ALL_INDUSTRIES",
        "screening_status":("MATCHES_NEED_HUMAN_REVIEW" if matches
                            else "NO_HIT_IN_PARTIAL_CATALOG"),
        "matches":matches[:12],
        "table_cell_text":(
           "发现疑似与官方淘汰/限制目录匹配的设备/工艺，待核实铭牌、工艺和目录适用范围。"
           if matches else "本次未命中当前已收录目录；不能据此证明设备未被国家或地方其他目录禁用。"),
        "final_illegal_determination":"NOT_PERFORMED",
        "human_review_required":True,
    }

def suggest_from_visual_objects(objects:list[str]) -> dict:
    """Photo-only candidates: independent bounded queries and local failure isolation."""
    matches={}
    errors=[]
    total=0
    count=0
    for index,obj in enumerate(objects[:30] if isinstance(objects,list) else []):
        if not isinstance(obj,str) or not obj.strip():
            continue
        count+=1
        # Keep input context, bounded to screen_equipment's public contract.
        try:
            result=screen_equipment({"equipment_name":obj.strip()[:250]})
            total=result["catalog_entries_count"]
            for hit in result["matches"]:
                key=hit["catalog_item_id"]
                if key not in matches:
                    matches[key]={**hit,"visual_object_indices":[],"visual_object_names":[]}
                target=matches[key]
                target["visual_object_indices"].append(index+1)
                target["visual_object_names"].append(obj[:250])
                target["matched_terms"]=list(dict.fromkeys(target["matched_terms"]+hit["matched_terms"]))
        except (OSError, ValueError, TypeError, RuntimeError, KeyError) as exc:
            errors.append({"object_index":index+1,"error_type":type(exc).__name__})
    state=("SCREENING_UNAVAILABLE" if count and len(errors)==count else
           "PARTIAL_SCREENING_NEEDS_REVIEW" if errors else
           "MATCHES_NEED_HUMAN_REVIEW" if matches else
           "NO_HIT_IN_PARTIAL_CATALOG" if count else "NOT_EVALUATED")
    return {"catalog_scope":"危化品淘汰目录2020第一批+2024第二批（19条初批结构化）",
            "catalog_entries_count":total,"coverage":"PARTIAL_NOT_ALL_INDUSTRIES",
            "screening_status":state,"matches":list(matches.values())[:12],
            "screening_errors":errors,"objects_screened":count-len(errors),
            "visual_only":True,
            "warning":"由照片对象名称检索；目录适用性及设备身份均待人工核验。筛查失败或无命中不代表合规。",
            "final_illegal_determination":"NOT_PERFORMED","human_review_required":True}
