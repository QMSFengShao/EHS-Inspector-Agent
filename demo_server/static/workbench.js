'use strict';
const $=(id)=>document.getElementById(id);

// A validated access code survives navigation/refresh in THIS tab only.
// Never store provider API keys or evidence in sessionStorage.
const ACCESS_SESSION_KEY='ehs-access-code-session-v1';
function readAccessCode(){
  try{return sessionStorage.getItem(ACCESS_SESSION_KEY)||'';}catch{return '';}
}
function writeAccessCode(code){
  try{if(code)sessionStorage.setItem(ACCESS_SESSION_KEY,code);else sessionStorage.removeItem(ACCESS_SESSION_KEY);}catch{}
}
function initSidebarPin(){
  const button=$('sidebarPin');
  let pinned=true;
  try{pinned=localStorage.getItem('ehs-sidebar-pinned-v1')!=='false';}catch{}
  const render=()=>{
    document.body.classList.toggle('sidebar-autohide',!pinned);
    button.setAttribute('aria-pressed',String(pinned));
    const label=pinned?'取消固定侧边栏（自动收起）':'固定侧边栏';
    button.title=label;button.setAttribute('aria-label',label);
  };
  button.addEventListener('click',()=>{
    pinned=!pinned;render();
    try{localStorage.setItem('ehs-sidebar-pinned-v1',String(pinned));}catch{}
  });
  render();
}
function statusOutput(message,kind){
  const el=$('statusCheckResult');
  el.textContent=message;el.dataset.kind=kind;
}
function checkStamp(start){
  return new Date().toLocaleTimeString('zh-CN',{hour12:false})+' · '+Math.round(performance.now()-start)+' ms';
}

const state={accessCode:readAccessCode(),spacingCases:[],equipmentItems:[],statusNeedsAccess:false};
const aqChapters=[
 ['6.1','编制专篇依据','references'],
 ['6.2','建设项目概况','project_overview'],
 ['6.3','建设项目危险性分析','hazard_analysis'],
 ['6.4.1','两重点一重大安全措施','major_hazards'],
 ['6.4.2','工艺系统安全设施','process_safety'],
 ['6.4.3','总平面布置与防火间距','plant_layout'],
 ['6.4.4','设备与管道安全','equipment_piping'],
 ['6.4.5','电气安全设计','electrical'],
 ['6.4.6','自控仪表与SIS','control_instrument'],
 ['6.4.7','电信/报警/通信','communication'],
 ['6.4.8','建构筑物设计','civil_design'],
 ['6.4.9','其他防范设施','other_controls'],
 ['6.4.10','事故应急与救援设施','emergency'],
 ['6.4.11','评价建议措施落实','evaluation_response'],
 ['6.4.12','HAZOP/SIL意见落实','hazop_sil'],
 ['6.5','结论与建议（须专业人员编写）','conclusions'],
 ['6.6','专篇附件及图纸索引','drawings']
];

const isoLocal=()=>{
 const d=new Date();
 return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
};
const value=(form,name)=>String(form.elements.namedItem(name)?.value??'').trim();
const checked=(form,name)=>Boolean(form.elements.namedItem(name)?.checked);
const numOrNull=(text)=>text.trim()===''?null:Number(text);
const list=(text)=>text.split(/[，,;；]/).map(x=>x.trim()).filter(Boolean).slice(0,25);
const node=(tag,text='',className='')=>{
 const el=document.createElement(tag);
 if(className)el.className=className;
 if(text)el.textContent=String(text);
 return el;
};
function flash(host,message,kind='info'){
 host.replaceChildren(node('p',message,'notice '+kind));
}
function authHeaders(){return state.accessCode?{'x-access-code':state.accessCode}:{};}
async function request(endpoint,{method='GET',body=null,blob=false}={}){
 let headers={...authHeaders()};
 if(body!==null)headers['Content-Type']='application/json';
 const send=()=>fetch(endpoint,{method,headers,
               ...(body===null?{}:{body:JSON.stringify(body)}),cache:'no-store'});
 let res=await send();
 if(res.status===401){
   requireLogin('登录已失效，请重新登录后手动提交。');
   throw Error('访问口令失效，请登录后重新操作。');
 }
 if(!res.ok){
   let message='';
   try{const j=await res.json();message=String(j.detail||j.message||'');}catch{}
   throw Error(message||'请求失败：HTTP '+res.status);
 }
 return blob?res:res.json();
}
function fireInput(form){
 const b=(prefix)=>({
   name:value(form,prefix+'_name'),
   building_use:value(form,prefix+'_use'),
   length_m:numOrNull(value(form,prefix+'_length')),
   width_m:numOrNull(value(form,prefix+'_width')),
   height_m:numOrNull(value(form,prefix+'_height')),
   fire_class:value(form,prefix+'_class'),
   fire_resistance:value(form,prefix+'_grade'),
   wall_characteristics:value(form,prefix+'_wall')
 });
 const manual={
  min_distance_m:numOrNull(value(form,'min_distance_m')),
  standard:value(form,'standard'),clause:value(form,'clause'),
  official_source_url:value(form,'official_source_url'),
  reviewer:value(form,'reviewer'),
  review_date:value(form,'review_date'),
  reviewed_by_qualified_person:checked(form,'reviewed_by_qualified_person'),
 };
 const reduction={
  proposed:checked(form,'proposed'),
  alternative_min_distance_m:numOrNull(value(form,'alternative_min_distance_m')),
  standard:value(form,'reduction_standard'),clause:value(form,'reduction_clause'),
  official_source_url:value(form,'reduction_url'),
  reviewer:value(form,'reduction_reviewer'),
  review_date:value(form,'reduction_review_date'),
  reviewed_by_qualified_person:checked(form,'reduction_reviewed'),
  all_conditions_evidenced:checked(form,'all_conditions_evidenced')
 };
 return {
   factory_name:value(form,'factory_name'),
   inspection_date:value(form,'inspection_date'),
   building_a:b('a'),building_b:b('b'),
   scenario:value(form,'scenario'),neighbor_type:value(form,'neighbor_type'),
   measured_distance_m:numOrNull(value(form,'measured_distance_m')),
   measurement_source:value(form,'measurement_source'),
   evidence_refs:list(value(form,'evidence_refs')),
   verified_rule:manual,proposed_reduction:reduction,
 };
}
function equipInput(form){
 return {
  equipment_name:value(form,'equipment_name'),model:value(form,'model'),
  inspection_date:value(form,'inspection_date'),
  process:value(form,'process'),material:value(form,'material'),
  notes:value(form,'notes'),
  asset_identity_verified:checked(form,'asset_identity_verified'),
  catalog_scope_verified:checked(form,'catalog_scope_verified'),
  official_item_reviewed:checked(form,'official_item_reviewed')
 };
}
function renderTable(host,headers,rows){
 const table=node('table');
 const thead=node('thead');const tr=node('tr');
 headers.forEach(h=>tr.append(node('th',h)));thead.append(tr);table.append(thead);
 const tbody=node('tbody');
 rows.forEach(values=>{
   const r=node('tr');
   values.forEach(v=>r.append(node('td',v===null||v===undefined?'待核实':String(v))));
   tbody.append(r);
 });
 table.append(tbody);host.append(table);
}
function link(href,label){
 const url=String(href||'');
 if(!/^https:\/\//i.test(url))return node('span',label);
 const a=node('a',label);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a;
}
function showSpacing(data){
 const host=$('spacingResult');host.replaceChildren();
 const title=node('h3','防火间距核算输出（非最终法律/消防设计结论）');host.append(title);
 const rule=data.numeric_rule||{};
 renderTable(host,['评价项','核验结果'],[
  ['建筑组合',data.building_a.name+' ↔ '+data.building_b.name],
  ['实测防火间距',data.actual_distance_m+' m'],
  ['所选适用规则及条号',(rule.standard||'尚无经核实适用条款')+' '+(rule.clause||'')],
  ['基准距离',rule.required_m?rule.required_m+' m':'待核定'],
  ['基准余量',data.margin_m===null?'未判定':data.margin_m+' m'],
  ['减距审查结果',data.relaxation_status],
  ['检查表拟填内容',data.table_cell_text],
 ]);
 if(rule.source_url)host.append(link(rule.source_url,'核查官方规范来源'));
 (data.warnings||[]).forEach(x=>host.append(node('p','需补证据：'+x,'warning')));
 $('spacingToDoc').disabled=false;
}
function showEquipment(data){
 const host=$('equipmentResult');host.replaceChildren();
 host.append(node('h3','设备／工艺目录筛查结果'));
 host.append(node('p',data.table_cell_text,'notice info'));
 if(!data.matches?.length)host.append(node('p','未命中不代表合规；当前目录只覆盖初批19项，必须复核行业目录、铭牌与工艺。'));
 (data.matches||[]).forEach(item=>{
  const card=node('article','','match');
  card.append(node('h4',item.catalog_name+' · '+item.catalog_type));
  card.append(node('p','适用范围/例外：'+item.scope_and_exceptions));
  card.append(node('p','检索状态：'+item.match_status));
  card.append(link(item.source_url,'查看应急管理部官方目录'));
  host.append(card);
 });
 $('equipmentToDoc').disabled=false;
}
function addCase(arr,payload,statusHost,button){
 const signature=JSON.stringify(payload);
 if(!arr.some(x=>JSON.stringify(x)===signature))arr.push(payload);
 flash(statusHost,'已加入本页待生成的文书资料（未保存到服务器磁盘）','success');
 button.disabled=true;
}
// The engineering tools do not execute model calls. Show current API
// configuration here, with a link to the single editable model-settings UI.
let activeDialog='',lastFocus=null,pendingModel=false,statusSeq=0,statusController=null;
function openDialog(name){
 if(!activeDialog&&name)lastFocus=document.activeElement;
 activeDialog=name;
 $('modelSettingsModal').classList.toggle('hidden',name!=='model');
 $('accessModal').classList.toggle('hidden',name!=='access');
 $('connectionPill').setAttribute('aria-expanded',String(name==='model'));
 document.body.classList.toggle('ehs-dialog-open',Boolean(name));
 if(name)$(name==='access'?'accessInput':'closeModelSettings').focus();
 else if(lastFocus?.isConnected)lastFocus.focus();
}
function setConnectionStatus(label,ready=false){
 $('connectionText').textContent=label;
 $('connectionPill').classList.toggle('online',ready);
}
function requireLogin(message){
 if(activeDialog==='model')pendingModel=true;
 state.statusNeedsAccess=true;state.accessCode='';writeAccessCode('');
 $('accessInput').value='';$('accessError').textContent=message;
 setConnectionStatus('需要登录');
 statusOutput('需要有效的访问口令，未检测模型服务。','error');
 openDialog('access');
}
async function refreshShellStatus(options={}){
 const login=typeof options.loginCode==='string';
 if(statusController&&!login&&!options.manual)return;
 if(statusController)statusController.abort();
 const seq=++statusSeq,controller=new AbortController(),started=performance.now();
 statusController=controller;
 const candidate=login?options.loginCode:state.accessCode;
 $('refreshStatus').disabled=true;setConnectionStatus('正在检测');
 statusOutput('正在检测后端连接和 API 配置……','running');
 const timer=setTimeout(()=>controller.abort(),10000);
 try{
  const res=await fetch('/api/status',{headers:candidate?{'X-Access-Code':candidate}:{},cache:'no-store',signal:controller.signal});
  if(seq!==statusSeq)return;
  if(res.status===401){requireLogin(candidate?'口令错误或已失效，请重新输入。':'首次访问，请输入口令。');return;}
  if(!res.ok)throw Error('HTTP '+res.status);
  const data=await res.json();
  if(seq!==statusSeq)return;
  state.accessCode=candidate;state.statusNeedsAccess=false;writeAccessCode(candidate);
  $('accessInput').value='';$('accessError').textContent='';
  if(activeDialog==='access'){const next=pendingModel?'model':'';pendingModel=false;openDialog(next);}
  const v=data.vision||{};
  $('modelName').textContent=v.model||'未配置';
  $('deploymentMode').textContent=v.remote?'服务器调用云端视觉 API':'服务器配置的模型服务';
  $('modelHelp').textContent=v.message||'尚未验证实际模型连接。';
  setConnectionStatus(v.ready?'默认 API 已配置':'默认 API 未配置',Boolean(v.ready));
  statusOutput('检测完成 · '+checkStamp(started)+'\n后端响应正常；'+(v.ready?'默认 API 配置已就绪':'默认 API 配置未就绪')+'；云端模型连通性未验证。',v.ready?'success':'warning');
 }catch(err){
  if(seq!==statusSeq)return;
  const detail=err.name==='AbortError'?'检测超时（10 秒）':String(err.message||err);
  setConnectionStatus('检测失败');statusOutput('检测失败 · '+checkStamp(started)+'\n'+detail,'error');
  if(login)$('accessError').textContent='无法验证口令：'+detail+'。请稍后重试。';
 }finally{
  clearTimeout(timer);
  if(seq===statusSeq){statusController=null;$('refreshStatus').disabled=false;}
 }
}
function initShellStatus(){
 initSidebarPin();
 $('connectionPill').addEventListener('click',()=>{
   if(state.statusNeedsAccess){pendingModel=true;openDialog('access');}
   else{openDialog('model');void refreshShellStatus();}
 });
 $('closeModelSettings').addEventListener('click',()=>openDialog(''));
 $('modelSettingsModal').addEventListener('click',e=>{if(e.target===$('modelSettingsModal'))openDialog('');});
 $('refreshStatus').addEventListener('click',()=>{void refreshShellStatus({manual:true});});
 $('accessForm').addEventListener('submit',async e=>{
  e.preventDefault();const code=$('accessInput').value;if(!code.trim())return;
  $('accessSubmit').disabled=true;$('accessError').textContent='正在验证口令……';
  try{await refreshShellStatus({loginCode:code});}finally{$('accessSubmit').disabled=false;}
 });
 document.addEventListener('keydown',e=>{
  if(!activeDialog)return;
  if(e.key==='Escape'&&activeDialog==='model'){e.preventDefault();openDialog('');}
  if(e.key==='Tab'){
   const modal=$(activeDialog==='model'?'modelSettingsModal':'accessModal');
   const list=[...modal.querySelectorAll('button:not(:disabled),input:not(:disabled),a[href]')].filter(x=>x.getClientRects().length);
   if(!list.length)return;
   if(e.shiftKey&&document.activeElement===list[0]){list.at(-1).focus();e.preventDefault();}
   else if(!e.shiftKey&&document.activeElement===list.at(-1)){list[0].focus();e.preventDefault();}
  }
 });
 void refreshShellStatus();
 window.addEventListener('pageshow',event=>{
   if(event.persisted){state.accessCode=readAccessCode();void refreshShellStatus({manual:true});}
 });
}
function init(){
 initShellStatus();
 document.querySelectorAll('input[type="date"]').forEach(x=>{if(!x.value)x.value=isoLocal();});
 // Each AQ chapter has its own editable evidence-backed input.
 const chapterHost=$('aqChapterFields');
 aqChapters.forEach(([no,title,key])=>{
    const label=node('label',no+' · '+title,'chapter-label');
    const ta=node('textarea');ta.rows=3;ta.name='aq_'+key;
    ta.maxLength=5000;ta.placeholder='填写已确认的设计资料、数据或图纸编号；不适用时说明理由';
    label.append(ta);chapterHost.append(label);
 });
 const docForm=$('documentsForm');
 const updateChapterDisplay=()=>{
   const isAQ=value(docForm,'template')==='aq3066_design_data';
   $('aqStructured').classList.toggle('hidden',!isAQ);
   if(isAQ)$('aqStructured').open=true;
 };
 docForm.elements.namedItem('template').addEventListener('change',updateChapterDisplay);
 updateChapterDisplay();
 $('scenario').addEventListener('change',()=>{
  const v=$('scenario').value;
  $('manualRule').open=v==='manual_verified_rule';
  const f=$('spacingForm');
  if(v==='a_factory_crowded')f.elements.namedItem('neighbor_type').value='人员密集场所';
  else if(v==='a_factory_open_flame')f.elements.namedItem('neighbor_type').value='明火或散发火花地点';
 });
 let lastSpacing=null,lastEquipment=null;
 $('spacingForm').addEventListener('submit',async(e)=>{
  e.preventDefault();
  const payload=fireInput(e.currentTarget);
  flash($('spacingResult'),'正在按已核定条款进行数值演算……');
  $('spacingToDoc').disabled=true;
  try{
   lastSpacing=payload;
   const result=await request('/api/engineering/fire-spacing',{method:'POST',body:payload});
   showSpacing(result);
  }catch(err){lastSpacing=null;flash($('spacingResult'),err.message,'error');}
 });
 $('spacingToDoc').addEventListener('click',()=>{
   if(!lastSpacing)return;
   addCase(state.spacingCases,lastSpacing,$('spacingResult'),$('spacingToDoc'));
   const f=$('documentsForm');
   if(!value(f,'company_name'))f.elements.namedItem('company_name').value=lastSpacing.factory_name;
 });
 $('equipmentForm').addEventListener('submit',async(e)=>{
  e.preventDefault();
  const payload=equipInput(e.currentTarget);
  flash($('equipmentResult'),'正在核对已收录的官方设备目录条目……');
  $('equipmentToDoc').disabled=true;
  try{
   lastEquipment=payload;
   const result=await request('/api/equipment/screen',{method:'POST',body:payload});
   showEquipment(result);
  }catch(err){lastEquipment=null;flash($('equipmentResult'),err.message,'error');}
 });
 $('equipmentToDoc').addEventListener('click',()=>{
   if(!lastEquipment)return;
   addCase(state.equipmentItems,lastEquipment,$('equipmentResult'),$('equipmentToDoc'));
 });
 $('documentsForm').addEventListener('submit',async(e)=>{
  e.preventDefault();
  const form=e.currentTarget;
  const selected=value(form,'template');
  const source={
   project_name:value(form,'project_name'),
   company_name:value(form,'company_name'),
   inspection_date:value(form,'inspection_date'),
   template:selected,
   document_language:'zh',
   hazchem_project_applicable:checked(form,'hazchem_project_applicable'),
   project_overview:value(form,'project_overview'),
   process_description:value(form,'process_description'),
   site_findings:value(form,'site_findings'),
   rectification_notes:value(form,'rectification_notes'),
   spacing_cases:state.spacingCases,
   equipment_items:state.equipmentItems,
   content_sections:Object.fromEntries(aqChapters.map(([, ,key])=>[
     key,value(form,'aq_'+key)||(
       key==='project_overview'?value(form,'project_overview'):
       key==='hazard_analysis'?value(form,'process_description'):
       key==='plant_layout'?value(form,'site_findings'):
       key==='evaluation_response'?value(form,'rectification_notes'):''
     )
   ])),
  };
  const button=form.querySelector('button[type="submit"]');
  if(button.disabled)return;
  button.disabled=true;
  flash($('documentsResult'),'正在生成可编辑的 DOCX 及内容预览……');
  try{
    const resp=await request('/api/documents/draft',{method:'POST',body:source,blob:true});
    const file=await resp.blob();
    const cd=resp.headers.get('content-disposition')||'';
    const filename=(/filename\*=UTF-8''([^;]+)/i.exec(cd)||[])[1];
    const name=filename?decodeURIComponent(filename):'EHS_结构化文书资料草稿.docx';
    const accepted=await EHSExportPreview.download({file,name,kind:'word'});
    if(accepted)flash($('documentsResult'),'独立 Word DOCX 草稿已生成。请在桌面版 Word 中复核分页、所有【待提供】字段和法律来源，再由专业人员审核。','success');
    else flash($('documentsResult'),'已取消下载，可继续修改资料后重新预览。');
  }catch(err){flash($('documentsResult'),err.message,'error');}
  finally{button.disabled=false;}
 });
}
document.addEventListener('DOMContentLoaded',init);
