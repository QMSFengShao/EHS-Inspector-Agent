"""EHS Inspector public-demo backend: server default API and visitor ephemeral BYOK.

Images are sanitized in memory, then relayed only after explicit consent.
No image database, persisted visitor key, arbitrary upstream URL, or legal conclusion.
"""
from __future__ import annotations

import json
import os
import time
import threading
from datetime import date, timezone, datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, Response

from .inference import DemoInputError, MAX_UPLOAD_BYTES, prepare_photo, run_demo
from .diagnostics import classify_error, record_failure, transport_kind
from .law_rag import status as law_rag_status, search as law_rag_search
from .legal_corpus import corpus_status, search_articles
from .engineering_precheck import precheck_fire_spacing, CASES as FIRE_SCENARIOS
from .equipment_screen import screen_equipment
from .structured_docs import create_docx, document_templates
from .providers import default_provider, default_status, default_model_choices, public_visitor_catalog, visitor_provider

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'static'
SAMPLES = ROOT / 'samples'
SAMPLE_IDS = {'scene-01': 'scene-01.jpg', 'scene-02': 'scene-02.jpg', 'scene-03': 'scene-03.jpg'}
ANALYSIS_GATE = threading.BoundedSemaphore(value=1)
BUDGET_LOCK = threading.Lock()
BUDGET = {'day': '', 'default': 0, 'visitor': 0}

app = FastAPI(title='EHS Inspector API-first Demo', docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware('http')
async def secure_response(request: Request, call_next):
    if request.method != 'GET':
        content_length = request.headers.get('content-length', '')
        if content_length.isdigit() and int(content_length) > MAX_UPLOAD_BYTES + 1024 * 1024:
            return JSONResponse({'detail': '请求体超过 9 MB 限制'}, status_code=413)
        origin = request.headers.get('origin')
        if origin and urlsplit(origin).netloc != request.headers.get('host', ''):
            return JSONResponse({'detail': '跨站请求已拒绝'}, status_code=403)
    if request.url.path.startswith('/api/'):
        access = os.getenv('EHS_DEMO_ACCESS_CODE', '')
        if access:
            import secrets
            if not secrets.compare_digest(request.headers.get('x-access-code', ''), access):
                return JSONResponse({'detail': '需要访问口令'}, status_code=401)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    return response


@app.get('/')
def home():
    return FileResponse(STATIC / 'index.html', media_type='text/html')


@app.get('/workbench')
def workbench():
    return FileResponse(STATIC / 'workbench.html', media_type='text/html')


@app.get('/assets/{asset}')
def static_file(asset: str):
    if asset not in ('app.css', 'app.js', 'workbench.css', 'workbench.js',
                     'offline.css', 'offline_store.js', 'offline_zip.js', 'offline_integration.js'):
        raise HTTPException(404)
    mime = 'text/css' if asset.endswith('.css') else 'application/javascript'
    return FileResponse(STATIC / asset, media_type=mime)


@app.get('/offline-sw.js')
def offline_shell_service_worker():
    return FileResponse(STATIC / 'offline-sw.js', media_type='application/javascript',
        headers={'Service-Worker-Allowed': '/'})


@app.get('/samples/{sample_id}')
def sample_file(sample_id: str):
    if sample_id not in SAMPLE_IDS:
        raise HTTPException(404)
    return FileResponse(SAMPLES / SAMPLE_IDS[sample_id], media_type='image/jpeg')


@app.get('/api/status')
def status():
    source_index = law_rag_status()
    official_index = corpus_status()
    retrieval_status = ('CANDIDATE_RETRIEVAL_AVAILABLE' if official_index.get('ready')
                        else 'SOURCE_TITLES_ONLY' if source_index.get('ready')
                        else 'UNAVAILABLE')
    return {'product': 'EHS Inspector Agent', 'version': 'v0.5.1-api-first-batch-generic',
            'vision': default_status(), 'default_models': default_model_choices(),
            'visitor_providers': public_visitor_catalog(),
            'legal_rag': retrieval_status,  # Retrieval is NOT a legal determination.
            'legal_applicability_review': 'HUMAN_REVIEW_REQUIRED',
            'source_reference_rag': source_index,
            'official_article_corpus': official_index,
            'engineering_workbench': {'ready': True, 'fire_scenarios':len(FIRE_SCENARIOS),
                                     'equipment_catalog_entries':19,
                                     'document_templates':len(document_templates()),
                                     'final_approval_automated':False},
            'samples': [{'id': k, 'url': '/samples/' + k, 'synthetic': True}
                        for k in SAMPLE_IDS]}


@app.get('/api/law-corpus/search')
def search_official_articles(q: str = '', limit: int = 6, on_date: str | None = None):
    if len(q) > 300:
        raise HTTPException(400, 'Search query exceeds 300 characters')
    try:
        matches = search_articles(q, limit=limit, on_date=on_date)
    except ValueError as exc:
        raise HTTPException(400, 'Invalid date or search parameters') from exc
    return {'index': corpus_status(), 'clauses': matches,
            'warning': '官方网页条文来源，未经过人工适用性、版本、条款完整性核验，不代表违法认定'}


@app.get('/api/law-rag/search')
def search_law_references(q: str = '', limit: int = 5):
    if len(q) > 300:
        raise HTTPException(400, 'Search query exceeds 300 characters')
    return {'index': law_rag_status(), 'references': law_rag_search(q, top_k=limit),
            'legal_validity': 'NOT_INDEPENDENTLY_VERIFIED'}



async def _workbench_json(request: Request) -> dict:
    data=await request.body()
    if len(data)>128*1024:
        raise HTTPException(413,"结构化数据超过128KB上限")
    try:
        value=json.loads(data)
    except (json.JSONDecodeError,UnicodeError):
        raise HTTPException(400,"请求必须是JSON对象") from None
    if not isinstance(value,dict):
        raise HTTPException(400,"请求必须是JSON对象")
    return value


@app.get('/api/engineering/fire-scenarios')
def fire_rule_scenarios():
    return {"cases":[{"id":k,"label":v["label"],"clause":v["clause"],
                       "min_m":v["min_m"]} for k,v in FIRE_SCENARIOS.items()],
            "source":"GB 55037—2022；其他工业建筑组合须先核对对应标准条款",
            "human_approval_required":True}


@app.post('/api/engineering/fire-spacing')
async def fire_spacing_workbench(request: Request):
    data=await _workbench_json(request)
    try: return precheck_fire_spacing(data)
    except (ValueError,TypeError) as exc:raise HTTPException(422,str(exc)) from exc


@app.post('/api/equipment/screen')
async def equipment_screen_workbench(request: Request):
    data=await _workbench_json(request)
    try:return screen_equipment(data)
    except (ValueError,TypeError) as exc:raise HTTPException(422,str(exc)) from exc


@app.get('/api/documents/templates')
def document_guide_templates():
    return {"templates":document_templates(),"authorization":"SOURCED_DRAFT_ONLY"}


@app.post('/api/documents/draft')
async def document_draft_workbench(request: Request):
    data=await _workbench_json(request)
    try:
        blob,filename=create_docx(data)
    except (ValueError,TypeError,KeyError) as exc:
        raise HTTPException(422,str(exc)) from exc
    from urllib.parse import quote
    return Response(
      content=blob,
      media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(filename),
               "X-EHS-Review-Status":"DRAFT_NOT_LEGAL_APPROVAL"}
    )



def _take_budget(mode: str) -> bool:
    # Memory-only single-process demo limit, NOT a billing-grade or durable quota.
    key = 'default' if mode == 'default' else 'visitor'
    fallback = 30 if key == 'default' else 100
    try:
        max_calls = max(0, min(10000, int(os.getenv('EHS_' + key.upper() + '_DAILY_LIMIT', str(fallback)))))
    except ValueError:
        max_calls = fallback
    today = datetime.now(timezone.utc).date().isoformat()
    with BUDGET_LOCK:
        if BUDGET['day'] != today:
            BUDGET.update(day=today, default=0, visitor=0)
        if BUDGET[key] >= max_calls:
            return False
        BUDGET[key] += 1
        return True


@app.post('/api/analyze')
async def analyze(request: Request,
                  sample_id: str | None = Form(None),
                  image: UploadFile | None = File(None),
                  rights_confirmed: bool = Form(False),
                  remote_consent: bool = Form(False),
                  law_rag_enabled: bool = Form(False),
                  provider_mode: str = Form('default'),
                  default_model: str | None = Form(None),
                  visitor_provider_id: str = Form(''),
                  visitor_model: str = Form(''),
                  visitor_api_key: str = Form(''),
                  response_language: str = Form('zh'),
                  reuse_successful_stages: bool = Form(False),
                  resume_token: str = Form(''),
                  acknowledge_retry: bool = Form(False)):
    if response_language not in ('zh', 'en'):
        raise HTTPException(400, 'Unsupported response language')
    if resume_token and (len(resume_token) > 64 or not acknowledge_retry):
        raise HTTPException(400, '续跑必须显式确认可能产生新的模型费用。')
    is_sample = sample_id in SAMPLE_IDS and image is None
    is_upload = image is not None and not sample_id
    if not (is_sample or is_upload):
        raise HTTPException(400, '请选择一张示例照片，或上传一张有效图片。')
    if is_upload and not rights_confirmed:
        raise HTTPException(400, '请确认有权使用上传的图片。')
    if provider_mode not in ('default', 'visitor'):
        raise HTTPException(400, '无效的模型来源')
    if provider_mode == 'default' and default_model is not None and default_model not in default_model_choices():
        raise HTTPException(400, '请选择演示站已开放的模型')
    try:
        provider = (default_provider(default_model) if provider_mode == 'default'
                    else visitor_provider(visitor_provider_id, visitor_model, visitor_api_key))
    except (ValueError, PermissionError) as exc:
        # No secrets or upstream paths in error output.
        if provider_mode == 'default':
            raise HTTPException(503, '服务器默认视觉 API 尚未正确配置，请管理员检查服务端环境变量。') from exc
        raise HTTPException(400, str(exc)) from exc
    if provider['remote'] and not remote_consent:
        raise HTTPException(400, '必须同意将此图片经演示服务器发送至所选远程模型服务。')
    if law_rag_enabled and not (law_rag_status()['ready'] or corpus_status()['ready']):
        raise HTTPException(503, 'Local source-reference index is not available')
    if is_sample:
        blob = (SAMPLES / SAMPLE_IDS[sample_id]).read_bytes()
    else:
        blob = await image.read(MAX_UPLOAD_BYTES + 1)
        await image.close()
    try:
        photo = prepare_photo(blob)
    except DemoInputError as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        del blob
    if not ANALYSIS_GATE.acquire(blocking=False):
        raise HTTPException(429, '已有一项分析任务正在运行，请稍后再试。')
    checkpoint = None
    try:
        if reuse_successful_stages or resume_token:
            from . import stage_reuse
            scope = stage_reuse.request_scope(photo, provider, response_language, law_rag_enabled)
            if resume_token:
                checkpoint = stage_reuse.resolve(resume_token, scope)
                if checkpoint is None:
                    raise HTTPException(409, '续跑令牌已失效，或图片、模型、语言、法规设置不匹配。')
        if not _take_budget(provider_mode):
            raise HTTPException(429, '该模型来源的演示请求已达到今日限额。')
        if reuse_successful_stages and checkpoint is None:
            checkpoint = stage_reuse.create(scope)
    except Exception:
        ANALYSIS_GATE.release()
        raise

    def stream_events():
        stage = 0
        stage_started = time.monotonic()
        try:
            kwargs = {'provider': provider}
            if response_language == 'en':
                kwargs['language'] = 'en'
            if law_rag_enabled:
                kwargs['law_rag_enabled'] = True
            if checkpoint is not None:
                kwargs['checkpoint'] = checkpoint
            for event in run_demo(photo, **kwargs):
                if checkpoint is not None:
                    # Existing clients still receive the same NDJSON event kinds.
                    # Opt-in clients can save the token before inference starts.
                    if event.get('event') in ('stage', 'stage_done', 'progress', 'partial_error'):
                        event = {**event, **checkpoint.metadata()}
                    elif event.get('event') == 'result':
                        event = {**event, 'data': {**event['data'], **checkpoint.metadata()}}
                if event.get('event') == 'stage':
                    stage = int(event.get('step', 0))
                    stage_started = time.monotonic()
                if event.get('event') == 'partial_error':
                    record_failure(code=event.get('error_code', 'GUIDED_CHECK_FAILURE'),
                                   stage=3, model=provider['model'],
                                   http_status=event.get('upstream_http_status'),
                                   transport=event.get('transport_kind'),
                                   stage_elapsed_seconds=event.get('stage_elapsed_seconds'))
                yield (json.dumps(event, ensure_ascii=False) + '\n').encode('utf-8')
        except Exception as exc:
            info = classify_error(exc)
            record_failure(code=info['error_code'], stage=stage,
                           model=provider['model'], http_status=info['upstream_http_status'],
                           transport=transport_kind(exc),
                           stage_elapsed_seconds=time.monotonic()-stage_started)
            # Do not send provider error bodies, API keys or raw exception strings to the client.
            metadata = checkpoint.metadata() if checkpoint is not None else {}
            yield (json.dumps({'event': 'error', 'step': stage, **info, **metadata},
                              ensure_ascii=False) + '\n').encode('utf-8')
        finally:
            if checkpoint is not None:
                checkpoint.finish()
            ANALYSIS_GATE.release()

    return StreamingResponse(stream_events(), media_type='application/x-ndjson',
                             headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})
