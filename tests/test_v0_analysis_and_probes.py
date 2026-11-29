"""All follow-up tests are offline. Never call a remote model."""
import io,json
from pathlib import Path
from unittest.mock import Mock,patch
import pytest
from PIL import Image
from eval.v0_tools import verify_payload_offline,validate_effort
from eval.analyze_v0_logs import stage_stats,channel_stats,keyword_audit
from eval.export_compact_review import keep_guided,make_rows,HUMAN
from eval.run_atomic_probe import PROBES,control_verdict,load_crops,roi_image,make_plan,request_probe
from eval.run_effort_ablation import compare_rows
from eval.sample_remaining_baseline import candidate_pairs,select,make_fragment

@pytest.fixture(autouse=True)
def no_network():
    with patch("requests.sessions.Session.request",side_effect=AssertionError("Real network prohibited")):
        yield

def cand(fact="通道被横杆遮挡",risk="通行受阻",status="abnormal_visible",check="G01"):
    return {"visible_fact":fact,"risk_candidate":risk,"uncertainty":"应急释放待核实","on_site_checks":["防误操作，需核实"],
            "status":status,"check_id":check}

def row(id="dev_01",slice="dev_observable_hazard"):
    c=cand()
    return {"image_id":id,"slice":slice,"open_candidates":[dict(c)],"guided_results":[dict(c),cand(status="insufficient_evidence",check="E03"),cand(status="not_in_frame",check="G02")],
            "latency_sec":10.0,"api_calls":4,"stage_calls":3,"stage_trace":[{"stage":"scene","latency_sec":2.0},{"stage":"open"},{"stage":"guided","output":{"results":[{}]}}],
            "expected_check_ids":["E03"],"ground_truth_fact":"目标待确认","error":None}

def test_stage_fields_only():
    calls,checks,times,missing,extra=stage_stats([row()])
    assert calls=={"scene":1,"open":1,"guided_1":1}
    assert times["scene"]==[2.0] and not times["open"]
    assert missing["open"]==1 and missing["guided_1"]==1
    assert checks["guided_1"]==1 and extra==1

def test_channels_and_bleed():
    total,checks,rows,slices=channel_stats([row()])
    assert total["open"]==1 and total["guided"]==3
    assert total["theme_overlap"]==total["text_overlap"]==1
    assert checks["E03"]["insufficient_evidence"]==1
    d=keyword_audit([row()])
    assert d["应急释放"]["Open"]["occurrences"]==1
    assert d["防误操作"]["Guided"]["occurrences"]==3
    assert d["防火间距"]["Open"]["occurrences"]==0
    assert d["防误操作"]["Guided"]["ids"]==["dev_01"]

def test_review_filters_and_empty_fields():
    a=row(); b=row("dev_12"); c=row("dev_23"); d=row("dev_11","dev_abstention")
    b["guided_results"].append(cand(status="insufficient_evidence",check="M01"))
    c["guided_results"].append(cand(status="insufficient_evidence",check="P01"))
    assert [g["check_id"] for g in a["guided_results"] if keep_guided(a,g)]==["G01"]
    assert [g["check_id"] for g in b["guided_results"] if keep_guided(b,g)]==["G01","M01"]
    assert [g["check_id"] for g in c["guided_results"] if keep_guided(c,g)]==["G01","P01"]
    assert [g["check_id"] for g in d["guided_results"] if keep_guided(d,g)]==["G01","E03"]
    rows,m=make_rows([a,b,c,d])
    assert m["raw_guided"]==14 and m["kept_guided"]==7 and m["folded_guided"]==7
    assert all(r[k]=="" for r in rows for k in HUMAN)

def blob():
    f=io.BytesIO();Image.new("RGB",(80,100),"white").save(f,format="PNG");return f.getvalue()

def test_probe_pair_and_crop(tmp_path):
    from eval.v0_tools import sha
    b=blob(); info={}
    for _,pos,neg,_ in PROBES:
        for key in (pos,neg):
            p=tmp_path/(key+".png");p.write_bytes(b);info[key]={"path":p,"orig_size":[80,100],"original_sha256":sha(b)}
    jobs=make_plan(info,load_crops('{"dev_08":[5,5,45,65]}'))
    assert len(jobs)==9
    assert sum(j["role"]=="negative_control" for j,_ in jobs)==4
    for pid,*_ in PROBES:
        pair=[j for j,_ in jobs if j["probe_id"]==pid and j["mode"]=="full_image"]
        assert {j["role"] for j in pair}=={"target","negative_control"}
        assert len({j["prompt_sha256"] for j in pair})==1
    assert [j["mode"] for j,_ in jobs].count("cropped_roi")==1
    assert control_verdict("negative_control","present_defect")=="FAIL_INDUCED_DEFECT"
    assert control_verdict("negative_control","insufficient_evidence")=="INCONCLUSIVE"
    with pytest.raises(ValueError):roi_image(b,[0,0,90,100])
    with pytest.raises(ValueError):roi_image(b,[0,0,10,20])
    with pytest.raises(ValueError):load_crops('{"dev_05":[0,0,40,40]}')
    with pytest.raises(ValueError):load_crops('{"dev_08":[0,0,40.5,40]}')

def test_probe_validates_model_response():
    photo=Mock(jpeg_bytes=b"fake")
    job={"question":"test","role":"negative_control"}
    with patch("demo_server.inference._post_json",return_value={"status":"present_defect","evidence":"example"}) as p:
        r=request_probe({},job,photo)
        assert r["control_check"]=="FAIL_INDUCED_DEFECT"
        assert p.call_count==1
    with patch("demo_server.inference._post_json",return_value={"status":"safe","evidence":"example"}):
        assert request_probe({},job,photo)["error"]=="ValueError"

def test_actual_adapter_payload_mock():
    from demo_server.responses_adapter import FIXED_REASONING_EFFORT
    assert FIXED_REASONING_EFFORT=="max"
    assert verify_payload_offline("max")["reasoning"]=={"effort":"max"}
    assert verify_payload_offline("high")["reasoning"]=={"effort":"high"}
    with pytest.raises(ValueError):validate_effort("high")
    from demo_server.responses_adapter import FIXED_REASONING_EFFORT as after
    assert after=="max"

def test_effort_compare():
    a=row();b=row();b["latency_sec"]=5.;b["api_calls"]=3
    results=compare_rows([a],{"dev_01":b},["dev_01"])
    assert results[0]["baseline_sec"]==10 and results[0]["trial_sec"]==5
    assert results[0]["trial_core"]=="E03:insufficient_evidence"
    assert compare_rows([a],{},["dev_01"])[0]["trial_error"]=="NOT_RUN"

def test_dry_run_guards(tmp_path,monkeypatch):
    from eval import run_atomic_probe as probe,run_effort_ablation as effort
    baseline=[row()]
    for mod in (probe,effort):
        monkeypatch.setattr(mod,"read_v0",lambda *a,**k:baseline)
        monkeypatch.setattr(mod,"manifest_inputs",lambda *a,**k:([{}]*4,{}))
        monkeypatch.setattr(mod,"private_path",lambda *a,**k:tmp_path/"no_write.jsonl")
        monkeypatch.setattr(mod,"actual_provider",Mock(side_effect=AssertionError("Provider invoked on dry run")))
    monkeypatch.setattr(probe,"make_plan",lambda *a,**k:[({"probe_run_id":str(i),"orig_size":[80,100],"processed_size":[80,100]},None) for i in range(8)])
    assert probe.main(["--dry-run"])==0
    assert effort.main(["--effort","high","--allow-unverified-effort","--dry-run"])==0
    assert not (tmp_path/"no_write.jsonl").exists()

def test_sampler_seed_and_exclusions():
    rows=[]
    for page in (32,36,40,43,49,54,62,73):
        for label in ("negative","positive"):
            rows.append({"pair_id":f"lift_p{page:03d}","pdf_page":page,"label":label,"sha256":f"{page}{label}","file":"x",
                         "source_hazard_description":"example","review_status":"NOT_REVIEWED"})
    assert select(rows,42,eligible_pages=set(range(1,100)))==select(rows,42,eligible_pages=set(range(1,100)))
    assert all(g[0]["pdf_page"]!=36 for _,g in candidate_pairs(rows,set(range(1,100))))
    rows[0]["single_photo_observable"]=False
    assert all(g[0]["pdf_page"]!=32 for _,g in candidate_pairs(rows))
    chosen=select(rows);fragment=make_fragment(chosen,42,6)
    assert len(fragment["images"])==10
    assert len({r["sha256"] for r in fragment["images"]})==10
    assert all(r["pdf_page"]!=36 and r["review_status"]=="NOT_REVIEWED" for r in fragment["images"])
    assert sum(r["candidate_is_hazard"] for r in fragment["images"])==5
