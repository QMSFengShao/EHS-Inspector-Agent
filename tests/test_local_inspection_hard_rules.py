"""Local EHS hard-rule regression; no network, no paid vision API."""
import io
import json
from pathlib import Path
from PIL import Image

from ehs_harness.inspection_hard_rules import (
    POLICY_REVISION, LOCAL_MODEL_RULES, classify_standard_use,
    review_fire_spacing_statement, enforce_on_guided_results,
)
from demo_server import inference


def test_published_2025_future_effective_2027_voluntary_not_error():
    r=classify_standard_use(
        inspection_on="2026-11-15",
        published_on="2025-12-31",
        effective_on="2027-01-01",
        voluntary_reference=True,
        current_requirements_confirmed=True,
        more_protective_confirmed=True,
    )
    assert r["status"]=="PUBLISHED_NOT_YET_EFFECTIVE"
    assert r["binding_now"] is False
    assert r["voluntary_reference_possible"] is True
    assert r["positive_proactive_practice_confirmed"] is True
    assert "肯定" in r["label"]
    assert r["needs_human_review"]


def test_not_assume_newer_standard_is_stricter_or_currently_binding():
    unverified=classify_standard_use(
        inspection_on="2026-11-15",
        published_on="2025-12-31",
        effective_on="2027-01-01",
        voluntary_reference=True,
    )
    assert unverified["status"]=="PUBLISHED_NOT_YET_EFFECTIVE"
    assert unverified["positive_proactive_practice_confirmed"] is False
    assert unverified["binding_now"] is False
    not_published=classify_standard_use(
        inspection_on="2026-11-15",
        published_on="2027-01-01",
        effective_on="2027-07-01",
        voluntary_reference=True,
        current_requirements_confirmed=True,
        more_protective_confirmed=True,
    )
    assert not_published["status"]=="NOT_YET_OFFICIALLY_PUBLISHED"
    assert not_published["voluntary_reference_possible"] is False
    assert not_published["binding_now"] is False
    no_date=classify_standard_use(
        inspection_on="2026-11-15", published_on=None, effective_on=None)
    assert no_date["status"]=="PUBLICATION_OR_EFFECTIVE_DATE_UNVERIFIED"
    invalid=classify_standard_use(
        inspection_on="2026-11-15", published_on="2027-12-01",effective_on="2026-01-01")
    assert invalid["status"]=="INCONSISTENT_SOURCE_DATES"


def test_actual_source_table_6_1_universal_10m_flagged_not_declared_noncompliant():
    # This is the exact "实际情况" sentence in source table 6-1, row 6.
    phrase="厂房之间及与民用建筑等的防火间距大于规范10m的距离要求。"
    r=review_fire_spacing_statement(phrase)
    assert r["applicable"] is True
    assert r["status"]=="APPLICABLE_CODE_AND_FACTS_REQUIRED"
    assert "UNIVERSAL_10M_UNSUPPORTED" in r["flags"]
    assert "FIRE_CLASS_AND_ADJACENCY_EVIDENCE_MISSING" in r["flags"]
    assert "MEASURED_DISTANCE_MISSING" in r["flags"]
    assert r["can_automatically_approve_reduced_distance"] is False


def test_pearlite_factory_not_automatically_entitled_to_lower_fire_distance():
    r=review_fire_spacing_statement(
        "这家珍珠岩加工厂风险不高，所以防火间距可适当放宽。",
        production_fire_class="戊类",
        neighboring_occupancy="民用建筑",
        fire_resistance_rating="二级",
        measured_distance_m=8.0)
    assert "UNSUPPORTED_FIRE_DISTANCE_RELAXATION" in r["flags"]
    assert not r["can_automatically_approve_reduced_distance"]
    # Even with a claimed reviewed exception, the program NEVER approves a
    # minimum: source facts and applicable standard are a human design task.
    exception=review_fire_spacing_statement(
        "在经核实适用规范条件下防火间距可适当放宽。",
        production_fire_class="戊类",
        neighboring_occupancy="戊类仓库",
        fire_resistance_rating="二级",
        measured_distance_m=8.0,
        verified_exception_clause="由具名设计审核人员核对的适用条款",
        verified_exception_conditions=True)
    assert exception["status"]=="CONDITIONAL_CODE_REDUCTION_FOR_HUMAN_REVIEW"
    assert exception["can_automatically_approve_reduced_distance"] is False


def test_model_unqualified_fire_10m_and_future_std_error_blocked():
    rows=[
        {"check_id":"G01","status":"insufficient_evidence",
         "visible_fact":"建筑外墙可见",
         "risk_candidate":"防火间距统一10m即符合要求。",
         "uncertainty":"需测量","on_site_checks":["测量距离"]},
        {"check_id":"G02","status":"insufficient_evidence",
         "visible_fact":"可见固定梯",
         "risk_candidate":"GB 4053.3-2025在2027年才正式发布，因此提前引用错误。",
         "uncertainty":"未知","on_site_checks":["复核发布日期"]},
        {"check_id":"F01","status":"insufficient_evidence",
         "visible_fact":"看到厂区建筑","risk_candidate":"需核实具体防火间距",
         "uncertainty":"照片不足","on_site_checks":["珍珠岩厂风险低，防火间距可以适当放宽"]},
    ]
    checked,num=enforce_on_guided_results(rows)
    assert num==3
    assert "EHS-HR-02" in checked[0]["local_hard_rule_flags"]
    assert "不能统一" in checked[0]["risk_candidate"] or "不得统一" in checked[0]["risk_candidate"]
    assert "EHS-HR-01" in checked[1]["local_hard_rule_flags"]
    assert "2027年才正式发布" not in checked[1]["risk_candidate"]
    assert checked[1]["visible_fact"]=="可见固定梯"
    assert "EHS-HR-02" in checked[2]["local_hard_rule_flags"]


def test_normal_observations_remain_unmodified():
    rows=[{"check_id":"G01","status":"insufficient_evidence",
           "visible_fact":"厂房墙面可见","risk_candidate":"需要测量间距",
           "uncertainty":"照片无法测量实际距离",
           "on_site_checks":["核查防火墙设计资料"]}]
    checked,num=enforce_on_guided_results(rows)
    assert num==0
    assert checked[0]["risk_candidate"]=="需要测量间距"
    assert checked[0]["local_hard_rule_flags"]==[]


def test_visual_demo_injects_hard_rules_even_if_rag_disabled(monkeypatch):
    prompts=[]
    def fake_post(provider,prompt,content,timeout=180):
        prompts.append((prompt,content))
        if len(prompts)==1:
            return {"scene_tags":["fire"],"visible_objects":["厂房"]}
        if len(prompts)==2:
            return {"observations":[]}
        payload=next(json.loads(x["text"]) for x in content
                     if x.get("type")=="text" and x["text"].startswith("{"))
        assert payload["local_hard_rules"]["revision"]==POLICY_REVISION
        return {"results":[{
            "check_id":q["check_id"],"photo_ids":[],
            "status":"insufficient_evidence","visible_fact":"厂房墙面可见",
            "risk_candidate":"防火间距一律10m就满足要求" if i==0 else "",
            "uncertainty":"尚无实测数据",
            "on_site_checks":["现场测量"],
        } for i,q in enumerate(payload["questions"])]}
    monkeypatch.setattr(inference,"_post_json",fake_post)
    pic=io.BytesIO()
    Image.new("RGB",(150,120),(120,110,105)).save(pic,format="PNG")
    photo=inference.prepare_photo(pic.getvalue())
    provider={"model":"fake","remote":False,"endpoint":"http://test","key":""}
    result=list(inference.run_demo(photo,provider=provider,law_rag_enabled=False))[-1]["data"]
    assert "GB 4053" not in prompts[0][0]
    assert "GB 4053" not in prompts[1][0]
    assert "GB 4053" in prompts[2][0]
    assert result["local_hard_rules"]["enabled"]
    assert result["local_hard_rules"]["flagged_guided_results"]>=1
    assert "EHS-HR-02" in result["guided_results"][0]["local_hard_rule_flags"]
    assert result["law_reference_rag"]["enabled"] is False


def test_cli_agent_uses_the_same_hard_rules():
    path=Path(__file__).resolve().parents[1]/"ehs_harness"/"agent.py"
    src=path.read_text(encoding="utf-8")
    assert "GUIDED_PROMPT + '\\n' + LOCAL_MODEL_RULES" in src
    assert "enforce_on_guided_results(guided_findings)" in src
