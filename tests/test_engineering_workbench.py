"""Offline integration tests: fire-distance arithmetic, equipment catalogs, DOCX."""
from io import BytesIO
from zipfile import ZipFile
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from docx import Document

from demo_server.app import app
from demo_server.engineering_precheck import precheck_fire_spacing
from demo_server.equipment_screen import screen_equipment,suggest_from_visual_objects
from demo_server.structured_docs import create_docx,document_templates

D="2026-11-15"

def building(name="厂房",cl="甲",use="生产车间"):
    return {"name":name,"length_m":30.0,"width_m":24.0,"height_m":8.0,
            "fire_class":cl,"fire_resistance":"二级",
            "building_use":use,"wall_characteristics":"防火墙有待核验"}

def pair(profile="a_factory_crowded",distance=48):
    return {"factory_name":"演示企业","inspection_date":D,
            "building_a":building("示例甲类厂房","甲"),
            "building_b":building("公众集散设施","戊","人员密集场所"),
            "neighbor_type":"人员密集场所","scenario":profile,
            "measured_distance_m":distance,"measurement_source":"现场测量记录A-01",
            "evidence_refs":["A-01","PLAN-02"]}

def manual(distance=8.0,baseline=10.0,alt=7.0):
    p=pair("manual_verified_rule",distance)
    p["building_a"]=building("珍珠岩粗加工车间","戊","工业生产")
    p["building_b"]=building("相邻戊类仓库","戊","仓库")
    p["neighbor_type"]="戊类仓库"
    p["verified_rule"]={
       "standard":"专业人员核定的适用标准",
       "clause":"X.X.X（需独立核证）",
       "min_distance_m":baseline,
       "official_source_url":"https://www.mohurd.gov.cn/example",
       "reviewer":"示例审查人","review_date":D,
       "reviewed_by_qualified_person":True,
    }
    p["proposed_reduction"]={
       "proposed":True,
       "alternative_min_distance_m":alt,
       "standard":"条件性条款（须独立核实）","clause":"XX.X",
       "official_source_url":"https://www.mohurd.gov.cn/example",
       "reviewer":"示例审查人","review_date":D,
       "reviewed_by_qualified_person":True,
       "all_conditions_evidenced":True,
    }
    return p

def test_builtin_exact_50_m_fail_and_pass_only_as_numeric():
    bad=precheck_fire_spacing(pair(distance=48))
    assert bad["numeric_rule"]["required_m"]=="50"
    assert bad["margin_m"]=="-2"
    assert bad["screening_status"]=="NUMERIC_BELOW_BASELINE"
    assert "初筛不符合要求" in bad["table_cell_text"]
    assert bad["automatically_approved"] is False
    okay=precheck_fire_spacing(pair(distance=54))
    assert okay["margin_m"]=="4"
    assert okay["screening_status"]=="NUMERIC_BASELINE_MET"
    assert "数值预核算" in okay["table_cell_text"]
    assert okay["automatically_approved"] is False

def test_class_a_50m_cannot_auto_waive_by_fabricated_exception():
    p=pair(distance=10)
    p["proposed_reduction"]=manual()["proposed_reduction"]
    r=precheck_fire_spacing(p)
    assert r["relaxation_status"]=="BLOCKED_IN_BUILTIN_MANDATORY_CASE"
    assert "不得放宽" in r["table_cell_text"]
    p["building_a"]["fire_class"]="戊"
    mismatch=precheck_fire_spacing(p)
    assert mismatch["screening_status"]=="INSUFFICIENT_RULE_EVIDENCE"
    assert not mismatch["numeric_rule"]

def test_manual_threshold_with_all_conditions_returns_candidate_not_approval():
    result=precheck_fire_spacing(manual())
    assert result["margin_m"]=="-2"
    assert result["alternate_margin_m"]=="1"
    assert result["relaxation_status"]=="CONDITIONAL_CANDIDATE_ONLY"
    assert result["automatically_approved"] is False
    assert "不自动批准" in result["table_cell_text"]
    fail=precheck_fire_spacing(manual(distance=6))
    assert fail["relaxation_status"]=="REJECTED_NUMERICALLY"
    assert "初筛不符合要求" in fail["table_cell_text"]
    missing=manual()
    missing["proposed_reduction"]["all_conditions_evidenced"]=False
    unproven=precheck_fire_spacing(missing)
    assert unproven["relaxation_status"]=="MISSING_REDUCTION_REQUIREMENTS"
    assert "不满足放宽审核条件" in unproven["table_cell_text"]

def test_no_legal_reference_and_missing_fields_fail_closed():
    p=manual()
    p["verified_rule"].pop("reviewer")
    r=precheck_fire_spacing(p)
    assert r["screening_status"]=="INSUFFICIENT_RULE_EVIDENCE"
    assert r["numeric_rule"] is None
    with pytest.raises(ValueError):
        precheck_fire_spacing(pair(distance=-1))
    with pytest.raises(ValueError):
        precheck_fire_spacing(pair(distance=float("nan")))
    with pytest.raises(ValueError):
        precheck_fire_spacing(pair(distance=True))

def test_equipment_partial_catalog_does_not_confuse_age_with_ban():
    old=screen_equipment({"equipment_name":"已经使用15年的颚式破碎机"})
    assert old["screening_status"]=="NO_HIT_IN_PARTIAL_CATALOG"
    assert "不能据此证明" in old["table_cell_text"]
    centrifuge=screen_equipment({"equipment_name":"敞开式离心机",
                                  "material":"易燃溶剂"})
    assert centrifuge["matches"]
    assert centrifuge["matches"][0]["catalog_type"]=="限制"
    assert centrifuge["matches"][0]["match_status"]=="POSSIBLE_CATALOG_HIT_NEEDS_IDENTIFICATION"
    pump=screen_equipment({"equipment_name":"填料密封离心泵","model":"P-220",
                           "material":"易燃化学品"})
    assert any(x["catalog_item_id"]=="2024-7" for x in pump["matches"])
    assert all(x["unverified_applicability"] for x in pump["matches"])

def test_equipment_visual_search_never_confirms_ban():
    r=suggest_from_visual_objects(["图上疑似敞开式离心机"])
    assert r["visual_only"]
    assert all(x["match_status"]=="POSSIBLE_CATALOG_HIT_NEEDS_IDENTIFICATION"
               for x in r["matches"])
    assert r["final_illegal_determination"]=="NOT_PERFORMED"

def test_generic_docx_is_real_and_contains_traceable_tables():
    blob,name=create_docx({
      "template":"generic_site_precheck","project_name":"示例项目",
      "company_name":"示例单位","inspection_date":D,
      "project_overview":"自用测试，不代表真实项目",
      "site_findings":"照片A-01。",
      "spacing_cases":[pair()],
      "equipment_items":[{"equipment_name":"敞开式离心机"}],
    })
    assert name.endswith(".docx") and len(blob)>15000
    with ZipFile(BytesIO(blob)) as z:
        assert z.testzip() is None
        assert "word/document.xml" in z.namelist()
    doc=Document(BytesIO(blob))
    full="\n".join(p.text for p in doc.paragraphs)
    assert "现场安全预检查" in full
    assert "待具名专业人员复核" in "\n".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
    assert any("初筛不符合要求" in c.text
               for t in doc.tables for row in t.rows for c in row.cells)

def test_aq3066_templates_require_scope_and_preserve_missing_data():
    assert len(document_templates())==2
    with pytest.raises(ValueError,match="未确认"):
        create_docx({"template":"aq3066_design_data","project_name":"示例项目"})
    with pytest.raises(ValueError,match="尚未实施"):
        create_docx({"template":"aq3066_design_data",
                    "inspection_date":"2025-11-15",
                    "hazchem_project_applicable":True})
    blob,_=create_docx({"template":"aq3066_design_data",
                       "inspection_date":D,
                       "hazchem_project_applicable":True,
                       "project_name":"演示危化品建设项目",
                       "company_name":"测试设计单位"})
    doc=Document(BytesIO(blob))
    full="\n".join(p.text for p in doc.paragraphs)
    assert "6.4.3" in full and "6.5" in full and "6.6" in full
    assert "AQ 3066—2025" in full
    assert "禁止编造" in full
    assert "待签" in full

def test_workbench_api_endpoints_and_safety(monkeypatch):
    monkeypatch.delenv("EHS_DEMO_ACCESS_CODE",raising=False)
    cli=TestClient(app)
    assert cli.get("/workbench").status_code==200
    assert cli.get("/assets/workbench.js").status_code==200
    assert cli.get("/assets/workbench.css").status_code==200
    assert "fire_scenarios" in cli.get("/api/status").json()["engineering_workbench"]
    bad=cli.post("/api/engineering/fire-spacing",json=pair())
    assert bad.status_code==200 and bad.json()["automatically_approved"] is False
    assert "初筛不符合要求" in bad.json()["table_cell_text"]
    assert cli.post("/api/engineering/fire-spacing",json={"bad":"data"}).status_code==422
    assert cli.post("/api/equipment/screen",json={"equipment_name":"颚式破碎机"}).status_code==200
    assert len(cli.get("/api/documents/templates").json()["templates"])==2
    doc=cli.post("/api/documents/draft",json={
        "template":"generic_site_precheck",
        "project_name":"示例","company_name":"测试"})
    assert doc.status_code==200
    assert doc.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert doc.headers["x-ehs-review-status"]=="DRAFT_NOT_LEGAL_APPROVAL"
    assert ZipFile(BytesIO(doc.content)).testzip() is None
    refused=cli.post("/api/documents/draft",json={"template":"aq3066_design_data"})
    assert refused.status_code==422

def test_document_input_caps_and_no_xss_via_scripts():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    text=(root/"demo_server"/"static"/"workbench.js").read_text(encoding="utf-8")
    assert "textContent" in text and "href" in text
    assert "innerHTML" not in text
