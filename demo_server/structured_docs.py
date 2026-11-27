"""Local-only, evidence-first DOCX drafting engine.

Templates:
  generic_site_precheck: industrial field visit + engineering/equipment annex.
  aq3066_design_data: hazardous chemical safety-facility design DATA DRAFT,
                       not an approved or signed professional design report.

Based on the headings and template controls of AQ 3066—2025 (in force
2026-07-01). Always leave missing facts open; never write a fictitious
professional signature or compliance finding. Nothing is saved server-side.
"""
from __future__ import annotations
from datetime import date
from io import BytesIO
from typing import Any
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .engineering_precheck import precheck_fire_spacing
from .equipment_screen import screen_equipment

OFFICIAL_GUIDE="AQ 3066—2025《危险化学品建设项目安全设施设计专篇编制导则》"
OFFICIAL_URL="https://www.mem.gov.cn/fw/flfgbz/bz/bzwb/202601/t20260115_591942.shtml"
MISSING="【待提供，禁止编造】"
AQ_CHAPTERS=(
 ("6.1","编制专篇依据","references"),
 ("6.2","建设项目概况","project_overview"),
 ("6.3","建设项目危险性分析","hazard_analysis"),
 ("6.4.1","重点监管对象与重大危险源安全措施","major_hazards"),
 ("6.4.2","工艺系统设计采用的安全设施","process_safety"),
 ("6.4.3","总平面布置及竖向布置","plant_layout"),
 ("6.4.4","设备与管道设计","equipment_piping"),
 ("6.4.5","电气设计","electrical"),
 ("6.4.6","自控仪表设计","control_instrument"),
 ("6.4.7","电信设计","communication"),
 ("6.4.8","建（构）筑物设计","civil_design"),
 ("6.4.9","其他防范设施","other_controls"),
 ("6.4.10","事故应急设施及应急救援设施","emergency"),
 ("6.4.11","安全评价及其他报告建议措施落实","evaluation_response"),
 ("6.4.12","HAZOP、SIL及其他评价意见落实","hazop_sil"),
 ("6.5","结论与建议","conclusions"),
 ("6.6","专篇附件与图纸索引","drawings"),
)
EXHIBITS=("安全条件审查意见书","建设项目区域位置图","总平面布置图",
          "装置平面布置图","工艺流程简图","爆炸危险区域划分图",
          "火灾报警系统图","可燃有毒气体探测布置图",
          "安全阀/爆破片一览表","可燃有毒气体探测器一览表")

def _field(obj,key,limit=4000):
    value=obj.get(key,"") if isinstance(obj,dict) else ""
    if not isinstance(value,(str,int,float)) or isinstance(value,bool):
        return MISSING
    cleaned=str(value).replace("\x00","").strip()
    return (cleaned[:limit] if cleaned else MISSING)

def _clean_title(v,maxlen=110):
    s=str(v or "未命名项目").strip()
    return s[:maxlen] if s else "未命名项目"

def _set_cell_bg(cell,color):
    tcPr=cell._tc.get_or_add_tcPr()
    shd=OxmlElement("w:shd")
    shd.set(qn("w:fill"),color)
    tcPr.append(shd)

def _style(doc):
    sec=doc.sections[0]
    sec.page_width=Cm(21.0);sec.page_height=Cm(29.7) # AQ 3066 App B: A4
    sec.top_margin=Cm(2.5);sec.bottom_margin=Cm(2.0)
    sec.left_margin=Cm(2.8);sec.right_margin=Cm(2.0)
    normal=doc.styles["Normal"]
    normal.font.name="宋体";normal.font.size=Pt(10.5)
    normal.font.color.rgb=RGBColor(42,52,55)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"),"宋体")
    normal.paragraph_format.space_after=Pt(6)
    for name,size in (("Title",18),("Heading 1",14),("Heading 2",12)):
        sty=doc.styles[name]
        sty.font.name="黑体";sty.font.size=Pt(size)
        sty.font.bold=True
        sty.font.color.rgb=RGBColor(22,72,66)
        sty._element.rPr.rFonts.set(qn("w:eastAsia"),"黑体")
        sty.paragraph_format.space_before=Pt(12)
        sty.paragraph_format.space_after=Pt(7)

def _paragraph(doc,s="",bold_prefix=""):
    p=doc.add_paragraph()
    if bold_prefix:p.add_run(bold_prefix).bold=True
    p.add_run(str(s))
    return p

def _table(doc,headers,rows):
    tab=doc.add_table(rows=1, cols=len(headers))
    tab.alignment=WD_TABLE_ALIGNMENT.CENTER
    tab.style="Table Grid"
    for i,header in enumerate(headers):
        cell=tab.rows[0].cells[i]
        cell.text=str(header)
        cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
        _set_cell_bg(cell,"EAF3EF")
        for para in cell.paragraphs:
            for run in para.runs:
                run.bold=True;run.font.size=Pt(9)
        # Repeat table header at page breaks
        trPr=tab.rows[0]._tr.get_or_add_trPr()
        tblHeader=OxmlElement("w:tblHeader")
        tblHeader.set(qn("w:val"),"true")
        trPr.append(tblHeader)
    for row in rows:
        if len(row)!=len(headers):
            raise ValueError("Row/header count mismatch")
        cells=tab.add_row().cells
        for i,v in enumerate(row):
            cells[i].text=str(v) if v not in (None,"") else MISSING
            cells[i].vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for para in cells[i].paragraphs:
                para.paragraph_format.space_after=Pt(3)
                for run in para.runs:
                    run.font.size=Pt(9)
    doc.add_paragraph()
    return tab

def _section(doc,title,body):
    doc.add_heading(title,level=1)
    _paragraph(doc,body if body and body!=MISSING else MISSING)

def _project_header(doc,project,company,heading,asof):
    p=doc.add_paragraph(style="Title")
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.add_run(heading)
    p=doc.add_paragraph()
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("仅供资料组织与内部预检，非正式技术审查结论").italic=True
    _table(doc,["项目","内容"],[
      ("建设项目名称",project),("企业名称",company),
      ("资料编制日期",asof),("文书状态","DRAFT · 待具名专业人员复核")
    ])

def _engineering_rows(spacing_cases):
    rows=[]
    for idx,case in enumerate(spacing_cases[:12],1):
        try:
            result=precheck_fire_spacing(case)
            rows.append((str(idx),result["building_a"]["name"]+" / "+
                         result["building_b"]["name"],
                         result["actual_distance_m"]+"m",
                         (result.get("numeric_rule") or {}).get("required_m",MISSING),
                         result["margin_m"] or MISSING,
                         result["table_cell_text"]))
        except (TypeError,ValueError,KeyError) as exc:
            rows.append((str(idx),"输入不完整",MISSING,MISSING,MISSING,
                         "待补正数据：" +str(exc)[:130]))
    return rows

def _equipment_rows(equipment_items):
    rows=[]
    for idx,item in enumerate(equipment_items[:30],1):
        try:
            result=screen_equipment(item)
            if result["matches"]:
                for match in result["matches"][:3]:
                    rows.append((str(idx),result["input"]["equipment_name"],
                      match["catalog_name"],match["catalog_type"],
                      match["scope_and_exceptions"]+"；"+match["match_status"]))
            else:
                rows.append((str(idx),result["input"]["equipment_name"],"当前局部目录无匹配",
                            "未证明允许使用","须继续检索其他现行目录、核对铭牌/工艺"))
        except (TypeError,ValueError) as exc:
            rows.append((str(idx),"待核实","资料不完整","未判定",str(exc)[:160]))
    return rows

def _review_summary(doc,spacing_cases,equipment_items):
    doc.add_heading("工程核算与淘汰目录核查（仅预检线索）",level=1)
    if spacing_cases:
        _paragraph(doc,"防火间距仅进行已知条款下的数值演算，不自动准许减距；需设计图纸、现场测距及法条专业审查。")
        _table(doc,["序号","建筑组合","实测","基准(m)","余量(m)","预核算结论"],
               _engineering_rows(spacing_cases))
    else:
        _paragraph(doc,"防火间距核算资料："+MISSING)
    if equipment_items:
        _paragraph(doc,"设备筛查目录仅覆盖应急管理部危化品第一、第二批19条；型号、用途、期限及例外须人工核实。")
        _table(doc,["序号","设备或工艺","疑似目录条目","类别","范围/后续核实"],
               _equipment_rows(equipment_items))
    else:
        _paragraph(doc,"设备清单、铭牌、使用工艺及接触物料："+MISSING)

def _site_doc(payload,doc,project,company,asof):
    _project_header(doc,project,company,"工业企业现场安全预检查资料草稿",asof)
    _section(doc,"一、项目概况",_field(payload,"project_overview"))
    _section(doc,"二、生产工艺、设备与危险源",_field(payload,"process_description"))
    _section(doc,"三、现场观察与证据",_field(payload,"site_findings"))
    _review_summary(doc,payload.get("spacing_cases",[]),payload.get("equipment_items",[]))
    _section(doc,"四、拟核实事项与整改建议",_field(payload,"rectification_notes"))
    _section(doc,"五、法规及技术标准检索来源",
             "防火间距：GB 55037—2022；危化品设备目录：应急管理部2020年第一批、2024年第二批。"
             "各项条款必须结合行业场景与现行版本独立核对。")
    _paragraph(doc,"编制人（待签）：________　专业复核人（待签）：________　日期：________")
    _paragraph(doc,"此文件为企业内部预检工作底稿，不构成工程设计批准、符合性认证或行政执法文书。")

def _aq_doc(payload,doc,project,company,asof):
    if payload.get("hazchem_project_applicable") is not True:
        raise ValueError("未确认是适用的危化品建设项目，不能使用AQ 3066专篇资料模板")
    _project_header(doc,project,company,
                    "危险化学品建设项目安全设施设计专篇资料组织草稿",asof)
    _paragraph(doc,"编制依据："+OFFICIAL_GUIDE+"（2026年7月1日实施）")
    _paragraph(doc,"本自动生成文件仅整理建设单位提交的技术资料，"
             "不代替有相应资质设计单位依法编制、复核、签章或提交审查。")
    content=payload.get("content_sections",{})
    if not isinstance(content,dict):
        raise ValueError("content_sections应为结构化字段对象")
    doc.add_heading("资料完整性及分章填报状态",level=1)
    completeness=[(no,heading,
                   "资料已录入，仍需核验" if _field(content,key)!=MISSING else "待补充资料")
                  for no,heading,key in AQ_CHAPTERS]
    _table(doc,["章节","编制内容","资料状态"],completeness)
    for no,heading,key in AQ_CHAPTERS:
        doc.add_heading(no+"　"+heading,level=1 if no.count(".")==1 else 2)
        text=_field(content,key)
        if no=="6.2":
            _paragraph(doc,"建设单位、项目位置、占地面积、生产规模、产品/原料/工艺流程、主要装置、"
                       "公用工程、周边敏感目标与工程设计资料需逐项列出。")
        elif no=="6.3":
            _paragraph(doc,"需按物料性质、库存、火灾危险性、重点监管物质/工艺、"
                       "重大危险源、外部安全防护距离与过程危险性等分析，并标注证据。")
        elif no=="6.4.3":
            _paragraph(doc,"必须核对建筑类型、危险性类别、耐火等级、总图与建筑之间的实际防火间距。")
        elif no=="6.4.8":
            _paragraph(doc,"逐座建筑填写结构形式、占地、建筑高度、火灾危险性类别、耐火等级等。")
        elif no=="6.5":
            _paragraph(doc,"不得由系统自动宣布安全设施符合国家标准。下述内容需具名设计与审核人员填写。")
        elif no=="6.6":
            _paragraph(doc,"附件应含审查意见书、区域位置图、总平面布置图、装置布置图、"
                       "工艺流程图以及适用的事故应急与检测布置图。")
        _paragraph(doc,text)
        if no=="6.4.3":
            _review_summary(doc,payload.get("spacing_cases",[]),payload.get("equipment_items",[]))
    doc.add_heading("附录资料核对清单（非原标准全文）",level=1)
    _table(doc,["附件/图纸","提供状态","文件编号/核对人"],[
      (name,"待提交/待核验",MISSING) for name in EXHIBITS
    ])
    doc.add_heading("引用及发布来源",level=1)
    _paragraph(doc,OFFICIAL_URL)
    _paragraph(doc,"需由建设单位和具备相应资质的设计单位按照AQ 3066—2025第5章、6章"
             "与规范性附录B校对字数、字号、封面、签署和设计深度。")
    _paragraph(doc,"建设单位审查（待签）：________　设计单位审查（待签）：________")
    _paragraph(doc,"文件性质：结构化资料草稿；不具有正式专篇的资质、签章或审批效力。")


def _en_field(payload, key):
    value=_field(payload,key)
    return "[EVIDENCE REQUIRED; DO NOT FABRICATE]" if value==MISSING else value

def _en_header(doc, project, company, asof, title):
    doc.add_heading(title, 0)
    _paragraph(doc, "INTERNAL EVIDENCE DRAFT ONLY — not a safety certification or legal determination.")
    _table(doc, ["Field", "Details"], [
        ("Project",project),("Company",company),("Date",asof),
        ("Status","DRAFT — named professional review required"),
    ])
    _paragraph(doc, "User-entered facts and original legal-source wording are retained without automatic translation.")

def _site_doc_en(payload,doc,project,company,asof):
    _en_header(doc,project,company,asof,"Industrial Site Safety — Preliminary Inspection Draft")
    _section(doc,"1. Project overview",_en_field(payload,"project_overview"))
    _section(doc,"2. Processes, equipment and possible hazards",_en_field(payload,"process_description"))
    _section(doc,"3. Site observations and evidence",_en_field(payload,"site_findings"))
    doc.add_heading("4. Engineering calculations and catalog-screening leads",level=1)
    if payload.get("spacing_cases") or payload.get("equipment_items"):
        _paragraph(doc,"The following original calculation records require professional verification. Source descriptions are preserved in Chinese.")
        _review_summary(doc,payload.get("spacing_cases",[]),payload.get("equipment_items",[]))
    else:
        _paragraph(doc,"No engineering or equipment-screening cases have been attached.")
    _section(doc,"5. Items for verification and proposed actions",_en_field(payload,"rectification_notes"))
    _section(doc,"6. Regulatory reference leads",
        "Original Chinese sources require independent verification of current version, exact provisions, jurisdiction and applicability. No compliance conclusion is made.")
    _paragraph(doc,"Prepared by (signature pending): ______  Professional reviewer: ______  Date: ______")
    _paragraph(doc,"This internal worksheet is NOT an approved engineering design, statutory inspection, or enforcement report.")

AQ_CHAPTERS_EN=(
 "Report preparation references","Project overview","Project hazard analysis",
 "Key regulated objects and major hazards","Process safety facilities",
 "Plant layout and vertical arrangement","Equipment and piping",
 "Electrical design","Instrumentation","Telecommunications",
 "Buildings and structures","Other preventive facilities",
 "Emergency facilities","Implementation of assessment recommendations",
 "Implementation of HAZOP/SIL recommendations","Conclusions and recommendations",
 "Annexes and drawings",
)

def _aq_doc_en(payload,doc,project,company,asof):
    if payload.get("hazchem_project_applicable") is not True:
        raise ValueError("AQ 3066 applicability must be confirmed by a qualified professional")
    _en_header(doc,project,company,asof,
        "Hazardous Chemical Project — Safety Facilities Design DATA DRAFT")
    _paragraph(doc,"Based on AQ 3066—2025 (source headings retained in Chinese). This document is NOT a signed design report.")
    _paragraph(doc,"Only a qualified design organization may prepare, verify, sign, and submit formal statutory documents.")
    content=payload.get("content_sections",{})
    if not isinstance(content,dict):
        raise ValueError("content_sections must be an object")
    doc.add_heading("Chapter completeness review",level=1)
    _table(doc,["Chapter","Topic (English / Original Chinese)","Evidence status"],[
        (no,en+" / "+cn,"Entered; verification pending" if _field(content,key)!=MISSING else "Evidence required")
        for (no,cn,key),en in zip(AQ_CHAPTERS,AQ_CHAPTERS_EN)
    ])
    for (no,cn,key),en in zip(AQ_CHAPTERS,AQ_CHAPTERS_EN):
        doc.add_heading(no+"  "+en+" / "+cn,level=1 if no.count(".")==1 else 2)
        _paragraph(doc,_en_field(content,key))
        if no=="6.4.3" and (payload.get("spacing_cases") or payload.get("equipment_items")):
            _paragraph(doc,"Supporting calculations and screening are retained in the source language for verification.")
            _review_summary(doc,payload.get("spacing_cases",[]),payload.get("equipment_items",[]))
    doc.add_heading("Annex checklist — original Chinese item names",level=1)
    _table(doc,["Annex / drawing (original)","Status","Document / reviewer"],[
        (name,"Pending review","[EVIDENCE REQUIRED]") for name in EXHIBITS
    ])
    doc.add_heading("Official source (original language)",level=1)
    _paragraph(doc,OFFICIAL_GUIDE)
    _paragraph(doc,OFFICIAL_URL)
    _paragraph(doc,"Validity, completeness, and applicability of the governing requirements must be checked by qualified professionals.")
    _paragraph(doc,"Project owner signature: ______  Design organization signature: ______")
    _paragraph(doc,"DRAFT ONLY — no statutory approval, certification or legal effect.")

def document_templates():
    return [
       {"id":"generic_site_precheck",
        "name":"工业企业现场安全预检查资料草稿",
        "scope":"工业企业现场预检，不是最终安全评价/整改指令",
        "source":"安全生产法规和本项目专业审核清单，待逐条核实"},
       {"id":"aq3066_design_data",
        "name":"危化品建设项目安全设施设计专篇资料组织草稿",
        "scope":"仅适用于AQ 3066—2025第1章规定的危化品建设项目；需有资质的设计单位编制正式专篇",
        "source":OFFICIAL_GUIDE,"official_url":OFFICIAL_URL,
        "effective_from":"2026-07-01"},
    ]

def create_docx(payload:dict)->tuple[bytes,str]:
    if not isinstance(payload,dict):raise ValueError("body must be an object")
    template=str(payload.get("template","generic_site_precheck"))
    language=str(payload.get("document_language","zh"))
    if language not in ("zh","en"):
        raise ValueError("Unsupported document language")
    if template not in {"generic_site_precheck","aq3066_design_data"}:
        raise ValueError("无效的文书类型")
    case_list=payload.get("spacing_cases",[])
    eq_list=payload.get("equipment_items",[])
    if (not isinstance(case_list,list) or len(case_list)>12
            or not isinstance(eq_list,list) or len(eq_list)>30):
        raise ValueError("防火间距最多12组，设备最多30项")
    project=_clean_title(payload.get("project_name"))
    company=_clean_title(payload.get("company_name"))
    asof=str(payload.get("inspection_date") or date.today().isoformat())
    try:date.fromisoformat(asof)
    except ValueError:raise ValueError("编制日期须使用YYYY-MM-DD") from None
    doc=Document();_style(doc)
    if template=="generic_site_precheck":
        if language=="en":
            _site_doc_en(payload,doc,project,company,asof)
            filename="EHS_Site_Inspection_Draft_EN.docx"
        else:
            _site_doc(payload,doc,project,company,asof)
            filename="EHS_现场预检查资料草稿.docx"
    else:
        if date.fromisoformat(asof)<date(2026,7,1):
            raise ValueError("AQ 3066—2025当时尚未实施，不能把它当作既有强制模板")
        if language=="en":
            _aq_doc_en(payload,doc,project,company,asof)
            filename="EHS_AQ3066_Design_Data_Draft_EN.docx"
        else:
            _aq_doc(payload,doc,project,company,asof)
            filename="EHS_危化品专篇资料组织草稿_AQ3066.docx"
    buf=BytesIO();doc.save(buf)
    return buf.getvalue(),filename
