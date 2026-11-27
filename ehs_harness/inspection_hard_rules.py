"""EHS Inspector Agent v0.5.1: field-review hard rules, not legal exemptions.

Hard rules apply to ALL model providers and operate without a model. They
distinguish published-but-not-yet-effective standards from genuine drafts, and
prevent arbitrary fire-separation distances or risk-category exemptions.

This is research triage, NOT a fire design approval or legal determination.
"""
from __future__ import annotations

from datetime import date
from typing import Any
import re

POLICY_REVISION = "v0.5.1-local-evidence-and-applicability-2026-11-15"

STANDARD_TIMELINE_RULE = {
    "id": "EHS-HR-01",
    "title": "已发布但尚未实施的新标准允许作为企业主动改进参考",
    "principle": (
        "先核验正式发布日期和实施日期。已正式发布、尚未施行的标准"
        "可以作为提前提升安全水平的自愿设计或整改参考，值得肯定，"
        "但不得直接作为检查当日已生效的强制判据。必须仍满足当日现行有效的要求；"
        "不得未经内容比较就断言新版更严格。未经正式发布的草案不能伪装成正式标准。"
    ),
    "example": "GB 4053.1/.2/.3—2025于2025-12-31发布，2027-01-01实施。",
}

FIRE_SPACING_RULE = {
    "id": "EHS-HR-02",
    "title": "防火间距不得统一以10米判定，也不得按企业名称自行放宽",
    "principle": (
        "应按检查日期适用的强制性建筑防火规范，结合建筑/厂房用途、"
        "生产及储存火灾危险性类别、耐火等级、建筑高度、相邻建筑属性、"
        "外墙/防火墙和开口条件、实际测量等确定防火间距。"
        "仅在适用的有效规范允许减距且相关工程条件得到证实后，"
        "才可提出规范范围内的条件性减距方案供专业设计/审核人员核定。"
        "珍珠岩加工厂等行业名称或'低风险'印象本身绝非减距依据，"
        "不能把任意小于10米判为符合，也不能把大于10米判为当然符合。"
    ),
    "mandatory_baseline": "GB 55037—2022《建筑防火通用规范》",
    "baseline_effective_on": "2023-06-01",
    "baseline_clause": "3.1.2",
    "legacy_reference": (
        "GB 50016—2014（2018年版）3.4.1的有关强制性条文自"
        "GB 55037—2022施行时废止；其他适用技术内容必须以不冲突为前提复核。"
    ),
}

# This context accompanies risk-assessment calls after the blind visual stages.
# The local Python validators below prevent the model from overriding the rules.
LOCAL_MODEL_RULES = """
Local EHS hard rules (higher priority than supplied RAG and report text):
1. For a STANDARD first distinguish publication date from effective date.
   A formally published future-effective edition may be a positive VOLUNTARY
   higher-safety benchmark if actually no weaker than the applicable current
   requirements. Do not label its mere anticipatory use as an error or violation.
   Do not cite it as legally mandatory before its effective date. A draft or
   truly unpublished future text is not an authenticated published standard.
   As a concrete date example, GB 4053.1/.2/.3-2025 was published on
   2025-12-31 and takes effect on 2027-01-01; 2027 is NOT its issue year.
2. For industrial building FIRE SEPARATION, never use one universal '10 m'
   rule, and never casually waive mandatory fire distance for a pearlite plant,
   a small enterprise, or apparent low risk. First establish actual fire hazard
   classifications, occupancy, fire-resistance ratings, heights, neighboring
   buildings, firewalls/openings, measurement and applicable standards.
   Any permitted reduction must be documented by a specific effective code
   provision and verified compensating conditions; never assume it from photos.
   GB 55037-2022 is mandatory and in effect since 2023-06-01; check its
   priority over older GB 50016 clauses. Do not judge compliance from a
   single photo, generic company type, or a reported 'over 10 m' alone.
3. Maintain distinct fields: OBSERVED visual facts, RISK hypotheses,
   SOURCE-based applicable standards for review, and HUMAN final decisions.
   If data or code is missing, say '待核实', and ask what to measure/retrieve.
No model output may bypass these hard rules, including when RAG is disabled.
"""

_DISTANCE_TEN = re.compile(r"(?<!\d)10\s*(?:m|米)(?![0-9a-zA-Z])", re.I)
_DISTANCE_NORMATIVE = re.compile(r"一律|统一|必须|不得小于|不应小于|规范|标准|合规|符合|满足|要求")
_FREE_RELAX = re.compile(r"可(?:以)?(?:适当)?放宽|直接放宽|降低(?:间距|要求)|缩小(?:间距|要求)|无需(?:满足|遵守)|不用(?:满足|遵守)")
_LOW_RISK = re.compile(r"珍珠岩|低风险|普通企业|一般企业|小型企业|没有特别|危害较小")
_FUTURE_4053 = re.compile(r"GB\s*4053(?:\.[123])?\s*[-—－]\s*2025",re.I)
_INCORRECT_PUBLICATION = re.compile(r"(?:2027年|2027\s*年)(?:才\s*|正式\s*)*(?:发[布行]|颁布)")
_UNQUALIFIED_ERROR = re.compile(r"引用错误|属于错误|是错误|使用错误|违法|违规|不得(?:提前)?引用|禁止提前")
_REPLACEMENT_FIRE = (
    "防火间距需先核定建筑火灾危险性、相邻用途、耐火等级、结构与防火措施，"
    "再依据检查日期有效规范和实测值审查；不得统一设为10m，也不得仅因行业风险印象放宽。"
)
_REPLACEMENT_STANDARD = (
    "该标准的发布日期、施行日期及当日适用版本须分别核实；"
    "已正式发布但尚未实施的新版可作自愿提升参考，不能替代当日有效的强制要求。"
)


def _iso(value: str | date) -> date:
    return value if isinstance(value,date) else date.fromisoformat(str(value))


def classify_standard_use(*, inspection_on: str | date,
                          published_on: str | date | None,
                          effective_on: str | date | None,
                          voluntary_reference: bool = False,
                          current_requirements_confirmed: bool = False,
                          more_protective_confirmed: bool = False) -> dict[str,Any]:
    """Deterministic date/status gate for document audits and later RAG.

    Returning a voluntary-reference status does NOT mean the site complies.
    """
    checked=_iso(inspection_on)
    if published_on is None or effective_on is None:
        return {
            "status":"PUBLICATION_OR_EFFECTIVE_DATE_UNVERIFIED",
            "binding_now":False,"voluntary_reference_possible":False,
            "label":"未核实发布/实施日期","needs_human_review":True,
        }
    released=_iso(published_on)
    in_force=_iso(effective_on)
    if in_force < released:
        return {"status":"INCONSISTENT_SOURCE_DATES",
                "binding_now":False,"voluntary_reference_possible":False,
                "label":"施行日期早于发布日期，请核对来源","needs_human_review":True}
    if checked < released:
        return {"status":"NOT_YET_OFFICIALLY_PUBLISHED",
                "binding_now":False,"voluntary_reference_possible":False,
                "label":"检查时尚未正式发布，不得冒充已发布标准；草案需明示属性",
                "needs_human_review":True}
    if checked < in_force:
        positive=(voluntary_reference and current_requirements_confirmed
                  and more_protective_confirmed)
        return {
            "status":"PUBLISHED_NOT_YET_EFFECTIVE",
            "binding_now":False,
            "voluntary_reference_possible":True,
            "positive_proactive_practice_confirmed":positive,
            "label":("企业超前参照更高安全水平，可予肯定；不作为当期强制判据"
                     if positive else
                     "可作为提前改进的参考；现行要求及新版严谨程度待核实"),
            "needs_human_review":True,
        }
    return {"status":"EFFECTIVE_DATE_REACHED_VERSION_REVIEW_NEEDED",
            "binding_now":None,
            "voluntary_reference_possible":False,
            "label":"已经到达实施日期，仍需检查修订废止状态和场景适用性",
            "needs_human_review":True}


def review_fire_spacing_statement(text: str, *,
        inspection_on: str | date = "2026-11-15",
        production_fire_class: str | None = None,
        neighboring_occupancy: str | None = None,
        fire_resistance_rating: str | None = None,
        measured_distance_m: float | None = None,
        verified_exception_clause: str | None = None,
        verified_exception_conditions: bool = False) -> dict[str,Any]:
    """Assess *information sufficiency*, not physical-fire compliance.

    Deliberately does not output an approved minimum distance. For a numeric
    conclusion the authorized engineer must trace the actual effective code.
    """
    _iso(inspection_on)
    text=str(text or "")
    is_fire=("防火间距" in text or "fire separation" in text.lower())
    if not is_fire:
        return {"applicable":False,"status":"NOT_APPLICABLE","flags":[],
                "needs_human_review":False}
    flags=[]
    if _DISTANCE_TEN.search(text) and _DISTANCE_NORMATIVE.search(text):
        flags.append("UNIVERSAL_10M_UNSUPPORTED")
    if _FREE_RELAX.search(text) and (_LOW_RISK.search(text) or not verified_exception_clause):
        flags.append("UNSUPPORTED_FIRE_DISTANCE_RELAXATION")
    if not production_fire_class or not neighboring_occupancy or not fire_resistance_rating:
        flags.append("FIRE_CLASS_AND_ADJACENCY_EVIDENCE_MISSING")
    if measured_distance_m is None:
        flags.append("MEASURED_DISTANCE_MISSING")
    elif measured_distance_m < 0:
        raise ValueError("Measured distance cannot be negative")
    reduction_proven=(bool(verified_exception_clause) and verified_exception_conditions)
    if _FREE_RELAX.search(text) and not reduction_proven:
        if "UNSUPPORTED_FIRE_DISTANCE_RELAXATION" not in flags:
            flags.append("UNSUPPORTED_FIRE_DISTANCE_RELAXATION")
    return {
        "applicable":True,
        "status":("CONDITIONAL_CODE_REDUCTION_FOR_HUMAN_REVIEW"
                  if reduction_proven else "APPLICABLE_CODE_AND_FACTS_REQUIRED"),
        "flags":flags,
        "can_automatically_approve_reduced_distance":False,
        "normative_baseline":"GB 55037—2022第3.1.2条及有效适用专项条款",
        "needs_human_review":True,
        "advice":_REPLACEMENT_FIRE,
    }


def enforce_on_guided_results(rows: list[dict]) -> tuple[list[dict],int]:
    """Block unsupported *normative* statements, preserving visual candidates.

    Does not change field observations like 'the image shows two buildings':
    only risky normative claims of 10m/future-edition error/blanket waiver.
    """
    flagged=0
    for row in rows:
        flags=[]
        fields=["visible_fact","risk_candidate","uncertainty"]
        for name in fields:
            value=str(row.get(name,""))
            if not value:
                continue
            if "防火间距" in value and (
                (_DISTANCE_TEN.search(value) and _DISTANCE_NORMATIVE.search(value))
                or (_FREE_RELAX.search(value) and _LOW_RISK.search(value))
            ):
                row[name]=_REPLACEMENT_FIRE
                flags.append("EHS-HR-02")
            elif _FUTURE_4053.search(value) and (
                _INCORRECT_PUBLICATION.search(value) or _UNQUALIFIED_ERROR.search(value)
            ):
                row[name]=_REPLACEMENT_STANDARD
                flags.append("EHS-HR-01")
        on_site=row.get("on_site_checks")
        if isinstance(on_site,list):
            clean=[]
            for suggestion in on_site:
                value=str(suggestion)
                if "防火间距" in value and (
                    (_DISTANCE_TEN.search(value) and _DISTANCE_NORMATIVE.search(value))
                    or (_FREE_RELAX.search(value) and _LOW_RISK.search(value))
                ):
                    clean.append(_REPLACEMENT_FIRE)
                    flags.append("EHS-HR-02")
                elif _FUTURE_4053.search(value) and (
                    _INCORRECT_PUBLICATION.search(value) or _UNQUALIFIED_ERROR.search(value)
                ):
                    clean.append(_REPLACEMENT_STANDARD)
                    flags.append("EHS-HR-01")
                else:
                    clean.append(value)
            row["on_site_checks"]=clean
        row["local_hard_rule_flags"]=sorted(set(flags))
        if flags:flagged+=1
    return rows,flagged


def model_rules_for_request() -> dict[str,Any]:
    return {
        "revision":POLICY_REVISION,
        "hard_rules":[
            {"id":STANDARD_TIMELINE_RULE["id"],
             "scope":"formally published versus future effective, voluntary uplift",
             "rule":"PUBLISHED_BUT_NOT_YET_EFFECTIVE_IS_NOT_AUTOMATIC_ERROR_OR_BINDING"},
            {"id":FIRE_SPACING_RULE["id"],
             "scope":"industrial fire separation and any reductions",
             "rule":"NO_UNIVERSAL_10M_AND_NO_UNSUPPORTED_FIRE_DISTANCE_RELAXATION"},
        ],
        "human_review_required":True,
    }
