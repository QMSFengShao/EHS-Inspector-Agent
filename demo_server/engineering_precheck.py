"""Traceable fire-separation engineering precheck.

Calculations never create a legal permission or replace qualified fire design.
Published mandatory *numeric* clauses are allowed only in a narrowly
matched, explicit scenario. Other factory configurations require a
professionally verified rulepack and site evidence.

All endpoints are deterministic and use Decimal for metre comparisons.
"""
from __future__ import annotations
from decimal import Decimal, InvalidOperation
from datetime import date
from urllib.parse import urlsplit
import re

FIRE_CODE="GB 55037—2022"
FIRE_CODE_URL="https://www.mohurd.gov.cn/gongkai/zc/wjk/art/2024/art_17339_770016.html"
FIRE_DESIGN_CLAUSE="3.1.2"
# Clause-specific numeric references are ONLY for these two known cases.
# Do not extend them by analogy to class-D/E or mixed-use buildings.
CASES={
 "a_factory_crowded": {
   "label":"甲类厂房与人员密集场所",
   "class_a":"甲","neighbor_type":"人员密集场所",
   "min_m":"50","clause":"3.2.1",
 },
 "a_factory_open_flame": {
   "label":"甲类厂房与明火或散发火花地点",
   "class_a":"甲","neighbor_type":"明火或散发火花地点",
   "min_m":"30","clause":"3.2.1",
 },
 "manual_verified_rule": {
   "label":"其他建筑组合（须提供经核验的适用条款和数值）",
   "class_a":None,"neighbor_type":None,"min_m":None,"clause":None,
 }
}
_ALLOWED_CLASS=set("甲乙丙丁戊")
_ALLOWED_GRADE={"一级","二级","三级","四级"}
_REQUIRED_BLDG=("name","length_m","width_m","height_m","fire_class","fire_resistance")
_MAX_TEXT=512

def _text(value, field, *, allow_blank=False,limit=_MAX_TEXT):
    value=str(value or "").strip()
    if len(value)>limit or (not allow_blank and not value):
        raise ValueError(field+" 缺失或过长")
    return value

def _number(value,field, *, zero_ok=False):
    if isinstance(value,bool) or value is None or value=="":
        raise ValueError(field+" 必须填写有效数字")
    try:
        result=Decimal(str(value))
    except (ValueError, InvalidOperation, TypeError):
        raise ValueError(field+" 格式错误") from None
    if not result.is_finite() or result>Decimal("100000"):
        raise ValueError(field+" 不是有效数值")
    if result<0 or (not zero_ok and result==0):
        raise ValueError(field+" 不允许小于或等于零")
    return result

def _building(data, side):
    if not isinstance(data,dict):
        raise ValueError(side+" 建筑信息缺失")
    b={}
    for key in ("name","fire_class","fire_resistance"):
        b[key]=_text(data.get(key),side+"."+key,limit=120)
    if b["fire_class"] not in _ALLOWED_CLASS:
        raise ValueError(side+" 火灾危险性类别须为甲/乙/丙/丁/戊")
    if b["fire_resistance"] not in _ALLOWED_GRADE:
        raise ValueError(side+" 耐火等级须为一级、二级、三级或四级")
    for dim in ("length_m","width_m","height_m"):
        b[dim]=_number(data.get(dim),side+"."+dim)
    b["building_use"]=_text(data.get("building_use"),side+".building_use",limit=120)
    b["wall_characteristics"]=_text(data.get("wall_characteristics","未核验"),
                                     side+".wall_characteristics",allow_blank=True,limit=320)
    return b

def _good_url(url):
    parsed=urlsplit(str(url or "").strip())
    return parsed.scheme=="https" and bool(parsed.hostname) and not parsed.username and not parsed.password

def _asof(value):
    try:
        v=date.fromisoformat(_text(value,"inspection_date"))
    except ValueError:
        raise ValueError("检查日期必须为YYYY-MM-DD") from None
    return v

def _bool(v):
    return v is True

def _fmt(num:Decimal):
    return format(num.quantize(Decimal("0.001")).normalize(),"f")

def precheck_fire_spacing(payload:dict)->dict:
    if not isinstance(payload,dict):
        raise ValueError("输入必须为对象")
    name=_text(payload.get("factory_name","未命名企业"),"企业名称",allow_blank=True,limit=160)
    when=_asof(payload.get("inspection_date",str(date.today())))
    a=_building(payload.get("building_a"),"building_a")
    b=_building(payload.get("building_b"),"building_b")
    actual=_number(payload.get("measured_distance_m"),"实测防火间距",zero_ok=True)
    measurement_source=_text(payload.get("measurement_source",""),
                             "距离测量来源",allow_blank=True,limit=300)
    inspection_evidence=payload.get("evidence_refs",[])
    if not isinstance(inspection_evidence,list) or len(inspection_evidence)>25:
        raise ValueError("evidence_refs应为最多25个证据编号")
    inspection_evidence=[_text(x,"证据编号",limit=120) for x in inspection_evidence]
    scenario=_text(payload.get("scenario","manual_verified_rule"),"适用场景")
    if scenario not in CASES:
        raise ValueError("不支持该内置核算场景")
    case=CASES[scenario]
    neighboring_use=_text(payload.get("neighbor_type",b["building_use"]),"相邻场所类型",limit=120)
    warnings=[]
    chosen=None
    if scenario!="manual_verified_rule":
        if a["fire_class"]!=case["class_a"] or neighboring_use!=case["neighbor_type"]:
            warnings.append("甲类厂房与相邻场所类型不匹配本内置条款，拒绝套用数值")
        elif when < date(2023,6,1):
            warnings.append("所选规范在检查日期尚未实施，不能按此条款判定")
        else:
            chosen={"required_m":Decimal(case["min_m"]),
                    "standard":FIRE_CODE,"clause":case["clause"],
                    "source_url":FIRE_CODE_URL,
                    "source_status":"OFFICIAL_CODE_CLAUSE_RESEARCHED_NOT_SITE_CERTIFIED",
                    "source_of_numeric_value":"GB 55037—2022第3.2.1条特定场景",
                    "basis":"BUILTIN_NARROW_CASE"}
    else:
        rule=payload.get("verified_rule") or {}
        if not isinstance(rule,dict):
            raise ValueError("verified_rule须为对象")
        if not (rule.get("min_distance_m") is not None
            and _bool(rule.get("reviewed_by_qualified_person"))
            and _text(rule.get("reviewer",""),"审核人",allow_blank=True)
            and _text(rule.get("standard",""),"标准",allow_blank=True)
            and _text(rule.get("clause",""),"条号",allow_blank=True)
            and _good_url(rule.get("official_source_url",""))):
            warnings.append("其他建筑组合尚未提交具名专业人员核对的适用标准、条号和基准间距")
        else:
            verified_on=_asof(rule.get("review_date",str(when)))
            if verified_on>when:
                warnings.append("规则复核日期晚于检查日期，不能直接视为检查当日已验证")
            else:
                chosen={"required_m":_number(rule["min_distance_m"],"核实基准间距",zero_ok=True),
                        "standard":_text(rule["standard"],"标准",limit=90),
                        "clause":_text(rule["clause"],"条号",limit=65),
                        "source_url":rule["official_source_url"],
                        "source_status":"REVIEWER_ATTESTED_REQUIRES_INDEPENDENT_CHECK",
                        "source_of_numeric_value":"具名审查人输入（非系统核证）",
                        "basis":"USER_REVIEWER_ATTESTED"}
    # The fire design parameters may warrant further rules. The dimensions
    # are required and recorded but are NEVER converted to a fake formula.
    warnings.append("长宽高只用于案例识别与资料记录，不能直接推导法定最小防火间距")
    if not inspection_evidence:
        warnings.append("缺少现场证据编号；须补充测量记录、图纸或照片")
    if not measurement_source:
        warnings.append("未填写距离测量来源，数值仅作输入演算")
    result={
        "factory_name":name,"inspection_date":str(when),"scenario":scenario,
        "building_a":{k:(_fmt(v) if isinstance(v,Decimal) else v) for k,v in a.items()},
        "building_b":{k:(_fmt(v) if isinstance(v,Decimal) else v) for k,v in b.items()},
        "neighbor_type":neighboring_use,"actual_distance_m":_fmt(actual),
        "measurement_source":measurement_source,"evidence_refs":inspection_evidence,
        "normative_context":FIRE_CODE+" 3.1.2；数值条款须具体匹配",
        "numeric_rule":None,"margin_m":None,
        "screening_status":"INSUFFICIENT_RULE_EVIDENCE",
        "relaxation_status":"NOT_EVALUATED",
        "table_cell_text":"待核实：缺少可确认适用的现行防火间距要求或必要工程资料，不能判断是否允许减距。",
        "human_fire_engineer_approval_required":True,
        "automatically_approved":False,
        "warnings":warnings,
    }
    if chosen is None:
        return result
    required=chosen["required_m"]
    result["numeric_rule"]={k:(_fmt(v) if isinstance(v,Decimal) else v) for k,v in chosen.items()}
    result["margin_m"]=_fmt(actual-required)
    result["screening_status"]="NUMERIC_BASELINE_MET" if actual>=required else "NUMERIC_BELOW_BASELINE"
    if actual>=required:
        result["relaxation_status"]="NOT_NEEDED"
        result["table_cell_text"]=(
          f"数值预核算：实测{_fmt(actual)}m，不小于所选{chosen['standard']}第"
          f"{chosen['clause']}条基准{_fmt(required)}m；仍须核对建筑条件、测量及适用性，"
          "不能直接出具合规结论。")
        return result
    reduction=payload.get("proposed_reduction") or {}
    if not isinstance(reduction,dict):
        raise ValueError("proposed_reduction须为对象")
    if not reduction.get("proposed"):
        result["relaxation_status"]="BASELINE_NOT_MET_NO_VALID_EXCEPTION"
        result["table_cell_text"]=(
          f"初筛不符合要求（待工程复核）：实测{_fmt(actual)}m低于所选"
          f"基准{_fmt(required)}m，差额{_fmt(required-actual)}m。"
          "未提供适用的减距条款及证明，不得自行放宽。")
        return result
    if scenario!="manual_verified_rule":
        warnings.append("该内置硬性数值场景不支持凭用户提交的减距公式自动豁免")
        result["relaxation_status"]="BLOCKED_IN_BUILTIN_MANDATORY_CASE"
        result["table_cell_text"]=(
          f"初筛不符合要求（待工程复核）：{_fmt(actual)}m低于"
          f"{_fmt(required)}m，未有适用的法定减距条件支持；不得放宽。")
        return result
    mandatory_fields=("standard","clause","official_source_url","reviewer","review_date")
    if not (all(_text(reduction.get(k,""),k,allow_blank=True) for k in mandatory_fields)
            and _bool(reduction.get("reviewed_by_qualified_person"))
            and _good_url(reduction.get("official_source_url",""))
            and _bool(reduction.get("all_conditions_evidenced"))
            and len(inspection_evidence)>0 and bool(measurement_source)):
        result["relaxation_status"]="MISSING_REDUCTION_REQUIREMENTS"
        result["table_cell_text"]=(
          f"不满足放宽审核条件（待核实）：实测{_fmt(actual)}m低于"
          f"基准{_fmt(required)}m；缺少已核实的减距条款、适用条件或测量证据。")
        return result
    reduced=_number(reduction.get("alternative_min_distance_m"),"条件性减距数值",zero_ok=True)
    if reduced>=required:
        result["relaxation_status"]="INVALID_EXCEPTION_THRESHOLD"
        result["table_cell_text"]="减距值不低于基准间距，规则录入有误；不得据此审批。"
        return result
    result["alternate_margin_m"]=_fmt(actual-reduced)
    result["proposed_reduction_reference"]={
        "standard":reduction["standard"],"clause":reduction["clause"],
        "source_url":reduction["official_source_url"],
        "reviewer":reduction["reviewer"],"status":"CLAIMED_REVIEWED_NOT_INDEPENDENTLY_CERTIFIED",
        "alternative_min_m":_fmt(reduced),
    }
    if actual<reduced:
        result["relaxation_status"]="REJECTED_NUMERICALLY"
        result["table_cell_text"]=(
          f"初筛不符合要求（待工程复核）：实测{_fmt(actual)}m"
          f"小于经申报的条件性减距阈值{_fmt(reduced)}m，"
          f"差额{_fmt(reduced-actual)}m；不得采用该减距方案。")
    else:
        result["relaxation_status"]="CONDITIONAL_CANDIDATE_ONLY"
        result["table_cell_text"]=(
          f"条件性减距数值预核算满足：实测{_fmt(actual)}m，"
          f"申报最低{_fmt(reduced)}m，余量{_fmt(actual-reduced)}m。"
          "该结果仅支持提交设计审查，须核实减距条款、全部附加条件和专业人员审核；不自动批准放宽。")
    return result
