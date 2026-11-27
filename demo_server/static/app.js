'use strict';
const $ = (id) => document.getElementById(id);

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

const ui = {
  mode: 'sample', sampleId: 'scene-01', file: null, imageObjectURL: null,
  result: null, busy: false, accessCode: readAccessCode(), provider: null, statusNeedsAccess:false,
  providerMode: 'default', visitorProviders: [], defaultModels: [],
  sourceRag: {ready:false,references_count:0}, officialRag: {ready:false,articles_count:0,documents_count:0},
  batchItems: [], activeUpload: -1, batchRunning: false, stopAfterCurrent: false,
  ragPreferenceInitialized: false
};
const sampleNames = {'scene-01':'场景 A · 工业出入口', 'scene-02':'场景 B · 带式输送设备', 'scene-03':'场景 C · 配电设施'};
const sceneNames = {general:'通用检查',egress:'出入口',machinery:'机械设备',electrical:'电气设施',height:'高处/平台',fire:'消防',storage:'物料堆存',vehicle:'车辆',pressure:'压力设备'};
const checkNames = {
  G01:'门洞、通道或出入口是否存在物理障碍？需辨别工程装置与堆放阻挡。',
  G02:'是否存在敞口、沟槽、绊倒点、湿滑或坠落危险？',
  G03:'可见风险处的警示、隔离措施情况如何？',
  G04:'设备、构件、通道与物料之间是否存在不寻常的位置关系？',
  M01:'可触及的旋转、夹挤或往复运动部位是否存在防护疑点？',
  M02:'输送机滚筒、夹点、通道和物料散落区域有何可见异常？',
  M03:'机械设备周围的人员通道、危险区域隔离如何？',
  E01:'电气柜开启、裸露部件、线缆及绝缘损伤是否可见？',
  E02:'电气设施周边是否存在水、植被、积尘或通道受阻？',
  E03:'接地连接外观能否看见？实际有效性仍须检测。',
  H01:'平台、楼梯、沟坑边缘的围护情况如何？',
  H02:'梯级、走道和作业通路是否存在可见损坏或障碍？',
  F01:'消防出口、消防设施及通道是否可接近？',
  F02:'是否有可见的可燃物堆放和点火源接近线索？',
  S01:'堆垛稳定性及对通道的影响如何？',
  S02:'是否存在粉尘或物料积聚、洒落？',
  V01:'厂内车辆与人员通道是否存在交叉或视线遮挡？',
  P01:'压力设备、气瓶和管线的外观支撑及防撞情况如何？'
};
const statusNames = {
 abnormal_visible:'可见异常线索',no_abnormality_visible:'所拍范围未见异常',
 insufficient_evidence:'证据不足',not_in_frame:'不在画面内',model_unanswered:'模型未完成'
};
function text(id,value){ $(id).textContent = String(value ?? ''); }
function show(id,yes){ $(id).classList.toggle('hidden',!yes); }
// Hash navigation is purely presentational: no analysis, upload or
// IndexedDB state is recreated when moving between the two views.
function syncShellView({scroll=false}={}){
  const inspect=location.hash==='#inspect';
  document.body.classList.toggle('view-inspect',inspect);
  document.body.classList.toggle('view-home',!inspect);
  show('homeView',!inspect);
  show('inspectView',inspect);
  document.querySelectorAll('.ehs-nav [data-shell-view]').forEach(link=>{
    const active=link.dataset.shellView===(inspect?'inspect':'home');
    link.classList.toggle('is-current',active);
    if(active)link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  });
  if(scroll)window.scrollTo({top:0,left:0,behavior:'instant'});
}
// Track the exact review revision of each completed result, not just a
// generic "saved" flag. A later edit must be protected again.
const reviewProtection=new WeakMap();
function reviewRevision(result,notes){
  return JSON.stringify(makeReviewerDraft(result,notes));
}
function markReviewProtected(result,revision,kind){
  if(!result)return;
  const previous=reviewProtection.get(result)||{};
  reviewProtection.set(result,{...previous,[kind]:revision});
  if(ui.result===result)refreshReviewSaveIndicators();
}
function isReviewProtected(result,notes){
  if(!result)return true;
  const revision=reviewRevision(result,notes);
  const recorded=reviewProtection.get(result);
  return Boolean(recorded&&(recorded.saved===revision||recorded.exported===revision));
}
function hasUnsavedAnalysis(){
  if(removingUploadPhoto||reviewAttachmentPending>0)return true;
  if(ui.mode==='upload'){
    if(ui.batchItems.length&&(!window.EHSOffline||window.EHSOffline.hasUnsavedLocal?.()))return true;
    for(const item of ui.batchItems){
      const notes=item.result&&item.result===ui.result?$('reviewNotes').value:item.notes;
      if(!isReviewProtected(item.result,notes))return true;
    }
  }
  return Boolean(ui.result&&!isReviewProtected(ui.result,$('reviewNotes').value));
}
function confirmInspectionLeave(){
  return !hasUnsavedAnalysis()||window.confirm('当前有原始照片、现场备注或审核记录尚未成功保存到本机，也未生成完整导出文件。\n建议先保存或导出，避免记录丢失。\n\n仍要切换页面吗？');
}
let allowNextNavigation=false;
function initShellNavigation(){
  syncShellView();
  document.querySelectorAll('[data-shell-view="home"],[data-shell-view="inspect"],.ehs-brand').forEach(link=>{
    link.addEventListener('click',event=>{
      if(event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
      event.preventDefault();
      const inspect=link.dataset.shellView==='inspect';
      const hash=inspect?'#inspect':'';
      if(location.hash!==hash){
        if(!inspect&&!confirmInspectionLeave())return;
        history.pushState(null,'',location.pathname+location.search+hash);
        syncShellView({scroll:true});
      }
    });
  });
  // Cross-document navigation gets the same explicit prompt. A confirmed
  // link navigation bypasses the native prompt once, not permanently.
  document.querySelectorAll('a[href="/workbench"]').forEach(link=>{
    link.addEventListener('click',event=>{
      if(event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
      if(!hasUnsavedAnalysis())return;
      event.preventDefault();
      if(!confirmInspectionLeave())return;
      allowNextNavigation=true;
      setTimeout(()=>{allowNextNavigation=false;},1500);
      location.assign(link.href);
    });
  });
  const syncHistory=()=>{
    if(document.body.classList.contains('view-inspect')&&location.hash!=='#inspect'&&!confirmInspectionLeave()){
      history.pushState(null,'',location.pathname+location.search+'#inspect');
    }
    syncShellView({scroll:true});
  };
  window.addEventListener('hashchange',syncHistory);
  window.addEventListener('popstate',syncHistory);
  // Reload, close and other navigations: modern browsers display their own
  // standard warning and do not allow custom beforeunload text.
  window.addEventListener('beforeunload',event=>{
    if(allowNextNavigation){allowNextNavigation=false;return;}
    if(hasUnsavedAnalysis()){event.preventDefault();event.returnValue='';}
  });
  window.addEventListener('pageshow',()=>{allowNextNavigation=false;});
}
function setWorkspacePhase(phase){
  const active=phase==='active';
  document.querySelector('.workspace').classList.toggle('is-active',active);
  document.querySelector('.page-shell').classList.toggle('analysis-active',active);
  if(!active)document.querySelector('.workspace').classList.remove('picker-open');
  const change=$('changeImageBtn'),again=$('reanalyzeQuickBtn');
  if(change)change.disabled=ui.busy;
  if(again)again.disabled=ui.busy;
}
let activeDialog='', dialogFocus=null, pendingDialog='';
const dialogIds={access:'accessModal',model:'modelSettingsModal',api:'apiSettingsModal'};
function openDialog(name){
  const previous=activeDialog;
  if(!previous&&name)dialogFocus=document.activeElement;
  activeDialog=name;
  for(const [key,id] of Object.entries(dialogIds))show(id,key===name);
  $('connectionPill').setAttribute('aria-expanded',String(name==='model'));
  $('modelMiniPill').setAttribute('aria-expanded',String(name==='model'));
  $('settingsBtn').setAttribute('aria-expanded',String(name==='api'));
  document.body.classList.toggle('model-settings-open',Boolean(name));
  document.body.classList.toggle('ehs-dialog-open',Boolean(name));
  if(name)$(name==='access'?'accessInput':name==='api'?'closeApiSettings':'closeModelSettings').focus();
  else if(dialogFocus?.isConnected)dialogFocus.focus();
}
function toggleModelSettings(open){if(open)requestDialog('model');else if(activeDialog==='model')openDialog('');}
function requestDialog(name){
  if(ui.statusNeedsAccess){pendingDialog=name;openDialog('access');return;}
  openDialog(name);
}
function requireLogin(message='请输入访问口令后登录。'){
  if(activeDialog==='model'||activeDialog==='api')pendingDialog=activeDialog;
  ui.statusNeedsAccess=true;ui.accessCode='';writeAccessCode('');
  $('accessInput').value='';text('accessError',message);
  $('logoutBtn').classList.add('hidden');
  text('connectionText','需要登录');$('connectionPill').classList.remove('online');
  statusOutput('登录状态失效，尚未检测模型配置。','error');
  openDialog('access');updateButton();
}
let statusSequence=0,statusController=null;
async function submitAccess(event){
  event?.preventDefault();
  const code=$('accessInput').value;
  if(!code.trim())return;
  $('accessSubmit').disabled=true;text('accessError','正在验证口令……');
  try{await refreshStatus({loginCode:code});}
  finally{$('accessSubmit').disabled=false;}
}
function initDialogs(){
  $('connectionPill').addEventListener('click',()=>requestDialog('model'));
  $('modelMiniPill').addEventListener('click',()=>requestDialog('model'));
  $('settingsBtn').addEventListener('click',()=>requestDialog('api'));
  $('closeModelSettings').addEventListener('click',()=>openDialog(''));
  $('closeApiSettings').addEventListener('click',()=>openDialog(''));
  $('goModelSettings').addEventListener('click',()=>requestDialog('model'));
  $('logoutBtn').addEventListener('click',()=>{
    pendingDialog='';requireLogin('已退出登录，请重新输入口令。');
  });
  $('accessForm').addEventListener('submit',submitAccess);
  for(const id of ['modelSettingsModal','apiSettingsModal'])$(id).addEventListener('click',e=>{if(e.target===$(id))openDialog('');});
  document.addEventListener('keydown',e=>{
    if(!activeDialog)return;
    if(e.key==='Escape'&&activeDialog!=='access'){e.preventDefault();openDialog('');}
    if(e.key==='Tab'){
      const list=[...$(dialogIds[activeDialog]).querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled),a[href]')].filter(x=>x.getClientRects().length);
      if(!list.length)return;
      if(e.shiftKey&&document.activeElement===list[0]){list.at(-1).focus();e.preventDefault();}
      else if(!e.shiftKey&&document.activeElement===list.at(-1)){list[0].focus();e.preventDefault();}
    }
  });
}
async function prepareQuickReanalysis(){
  if(ui.busy||reviewAttachmentPending>0)return;
  if(ui.mode==='sample'){
    clearResults();
  }else{
    const index=ui.activeUpload;
    const item=ui.batchItems[index];
    if(!item)return;
    if(['failed','uncertain'].includes(item.status)){
      if(!window.EHSOffline?.requeueSelected(index))return;
    }else if(item.status==='done'){
      if(!window.confirm('重新分析可能再次产生 API 费用。上一版审核意见、原图、附件及标注将完整归档，新的分析从空白审核草案开始。是否重新排队？'))return;
      const workspace=document.querySelector('.workspace'),wasInert=workspace.inert;
      ui.busy=true;workspace.inert=true;renderBatch();updateButton();
      try{
        const archiveId=await window.EHSOffline?.archiveAndRequeue(index);
        if(!archiveId){window.alert('上一版未能安全归档，未重新排队。');return;}
        item.status='pending';item.result=null;item.error='';item.progress=null;item.notes='';item.previousAttemptId=archiveId;
        $('offlineManualNotes').value='';$('reviewNotes').value='';
        showUploadItem(index,true);
      }finally{ui.busy=false;workspace.inert=wasInert;renderBatch();updateButton();}
    }else clearResults();
    $('rightsConfirm').checked=false;
  }
  $('remoteConsent').checked=false;
  setWorkspacePhase('idle');
  updateButton();
  $('analyzeBtn').scrollIntoView({behavior:'smooth',block:'center'});
}

function setBadge(name,cls){ $('analysisBadge').textContent=name;$('analysisBadge').className='label '+cls; }
function clearResults(){ ui.result=null; show('ragResultSection',false);$('ragMatches').replaceChildren();show('completeState',false); show('runningState',false);show('errorState',false);show('idleState',true);setBadge('尚未开始','pending');$('reviewNotes').value='';setWorkspacePhase('idle'); }
async function preserveEvidenceBeforeReplace(){
  if(!window.EHSOffline?.hasUnsavedLocal?.())return true;
  if(reviewAttachmentPending>0){window.alert('正在处理补充证据，请先完成附件操作。');return false;}
  const workspace=document.querySelector('.workspace'),wasInert=workspace.inert;
  ui.busy=true;workspace.inert=true;renderBatch();updateButton();
  try{return await window.EHSOffline.beforeReplace();}
  finally{ui.busy=false;workspace.inert=wasInert;renderBatch();updateButton();}
}
async function setMode(mode){
  if(ui.busy || !['sample','upload'].includes(mode)||ui.mode===mode) return;
  // A change of evidence source always begins a new inspection. Never reuse
  // another source's images, per-image notes, or inferred review findings.
  if(ui.mode!==mode){
    if(reviewAttachmentPending>0)return;
    if(window.EHSOffline?.hasUnsavedLocal?.()&&!await preserveEvidenceBeforeReplace())return;
    ui.batchItems=[];ui.activeUpload=-1;ui.file=null;ui.stopAfterCurrent=false;
    $('rightsConfirm').checked=false;
  }
  ui.mode=mode;const sample=mode==='sample';show('sampleArea',sample);show('uploadArea',!sample);
  show('rightsConfirmRow',!sample);
  $('modeSample').classList.toggle('active',sample);$('modeUpload').classList.toggle('active',!sample);
  $('modeSample').setAttribute('aria-selected',String(sample));$('modeUpload').setAttribute('aria-selected',String(!sample));
  updatePreview();clearResults();renderBatch();updateButton();
  window.EHSOffline?.onModeChange(mode);
}
function selectSample(id){ if(!sampleNames[id]) return; ui.sampleId=id;
 document.querySelectorAll('.sample-tile').forEach(el=>{const chosen=el.dataset.id===id;el.classList.toggle('selected',chosen);el.setAttribute('aria-pressed',String(chosen));});
 updatePreview();clearResults(); }
function releaseObjectURL(){if(ui.imageObjectURL) URL.revokeObjectURL(ui.imageObjectURL);ui.imageObjectURL=null;}
function updatePreview(){
  releaseObjectURL();
  const empty=ui.mode==='upload'&&!ui.file;
  $('previewImage').classList.toggle('hidden',empty);
  $('previewImage').closest('.image-frame').classList.toggle('is-empty-upload',empty);
  if(ui.mode==='sample'){
    $('previewImage').src='/samples/'+ui.sampleId;text('previewLabel',sampleNames[ui.sampleId]+' · AI 生成');
  }else if(ui.file){
    ui.imageObjectURL=URL.createObjectURL(ui.file);$('previewImage').src=ui.imageObjectURL;
    text('previewLabel','访客上传 · '+ui.file.name.slice(0,35));
  }else{
    $('previewImage').removeAttribute('src');text('previewLabel','等待上传现场图片');
  }
}
const MAX_BATCH_PHOTOS = 8;
let removingUploadPhoto=false;
function photoRemoveButton(className,label){
  const button=elt('button',className);
  button.type='button';button.title=label;button.setAttribute('aria-label',label);
  const ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg');
  for(const [key,value] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':'1.8','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'}))svg.setAttribute(key,value);
  for(const d of ['M4 7h16','M9 7V4h6v3','M6 7l1 13h10l1-13','M10 10v6','M14 10v6']){
    const path=document.createElementNS(ns,'path');path.setAttribute('d',d);svg.append(path);
  }
  button.append(svg);return button;
}
async function removeUploadPhoto(index){
  if(ui.busy||removingUploadPhoto||ui.mode!=='upload'||!ui.batchItems[index])return false;
  if(reviewAttachmentPending>0){window.alert('正在处理补充证据，请先完成附件操作。');return false;}
  if(ui.activeUpload>=0&&ui.batchItems[ui.activeUpload])ui.batchItems[ui.activeUpload].notes=$('offlineManualNotes').value;
  const item=ui.batchItems[index];
  const keepHistory=Boolean(item.result||item.notes||item.attempts||item.progress||item.error||item.status!=='pending');
  if(keepHistory&&!window.confirm('删除本轮中的这张照片？\n\n已有分析结果、人工复核及原始证据将单独保留在本机历史记录中，不会永久删除。'))return false;
  const oldIndex=ui.activeUpload;
  const nextIndex=ui.batchItems.length===1?-1:index===oldIndex?Math.min(index,ui.batchItems.length-2):oldIndex-(index<oldIndex?1:0);
  const workspace=document.querySelector('.workspace'),wasInert=workspace.inert;
  removingUploadPhoto=true;ui.busy=true;workspace.inert=true;renderBatch();updateButton();
  let success=false;
  try{
    success=await window.EHSOffline.removePhotoFromSession(index,nextIndex,keepHistory);
    if(!success){window.alert('本机记录更新失败，照片未移除。请检查存储状态后重试。');return false;}
    ui.batchItems.splice(index,1);ui.activeUpload=-1;ui.file=null;
    $('rightsConfirm').checked=false;$('remoteConsent').checked=false;
    if(ui.batchItems.length){
      text('uploadName','当前批次 '+ui.batchItems.length+' 张图片 · 每张独立发起模型调用');
      showUploadItem(Math.max(0,nextIndex),true);
    }else{
      clearResults();$('offlineManualNotes').value='';
      text('uploadName','请仅上传拥有使用权、且获准进行 AI 分析的照片。');
      updatePreview();
    }
    return true;
  }finally{
    ui.busy=false;removingUploadPhoto=false;workspace.inert=wasInert;
    renderBatch();updateButton();window.EHSOffline?.refreshHistory();
  }
}
async function receiveFiles(fileList){
  if(ui.busy) return;
  const files=Array.from(fileList||[]);
  if(!files.length) return;
  if(files.length>MAX_BATCH_PHOTOS){
    text('uploadName','最多一次选择 '+MAX_BATCH_PHOTOS+' 张，请重新选择。');return;
  }
  const valid=files.every(f=>{
    const ext=f.name.split('.').pop().toLowerCase();
    return ['jpg','jpeg','png','webp'].includes(ext)&&f.size>0&&f.size<=8*1024*1024;
  });
  if(!valid){
    text('uploadName','图片格式或大小无效：仅支持 JPG / PNG / WebP，单张最多 8 MB。');return;
  }
  if(reviewAttachmentPending>0)return;
  if(window.EHSOffline?.hasUnsavedLocal?.()&&!await preserveEvidenceBeforeReplace())return;
  ui.batchItems=files.map(f=>({file:f,status:'pending',result:null,error:'',notes:''}));
  ui.activeUpload=0;
  ui.file=files[0];
  text('uploadName',files.length+' 张图片待分析 · 每张独立发起模型调用');
  clearResults();$('offlineManualNotes').value='';updatePreview();renderBatch();updateButton();
  window.EHSOffline?.onReceiveFiles();
}
function renderBatch(){
  const visible=ui.mode==='upload'&&ui.batchItems.length>0;
  show('batchPanel',visible);
  const removePreview=$('removePreviewBtn');
  show('removePreviewBtn',visible&&ui.activeUpload>=0&&Boolean(ui.file));
  removePreview.disabled=ui.busy||removingUploadPhoto;
  if(!visible){text('analyzeBtnLabel','开始视觉分析');return;}
  const done=ui.batchItems.filter(x=>x.status==='done').length;
  const failed=ui.batchItems.filter(x=>['failed','uncertain'].includes(x.status)).length;
  const running=ui.batchItems.filter(x=>x.status==='running').length;
  text('batchSummary',done+' 成功 / '+failed+' 失败 / '+ui.batchItems.length+' 张'+(running?' · 正在分析':''));
  const remaining=ui.batchItems.filter(x=>x.status==='pending').length;
  text('analyzeBtnLabel',remaining?'依次分析 '+remaining+' 张图片':'无待分析任务 · 失败项需人工确认后重新排队');
  const list=$('batchList');list.replaceChildren();
  ui.batchItems.forEach((item,i)=>{
    const button=elt('button','batch-item'+(i===ui.activeUpload?' current':''),'');
    button.type='button';button.disabled=ui.busy;
    const label=elt('span','batch-name',(i+1)+'. '+item.file.name);
    const descriptions={pending:'待分析',running:'分析中',done:'完成',failed:'失败',uncertain:'结果未确定／可能已计费'};
    const state=elt('span','batch-status '+item.status,descriptions[item.status]||'待分析');
    button.append(label,state);
    button.addEventListener('click',()=>showUploadItem(i));
    const row=elt('div','batch-photo-row');
    const remove=photoRemoveButton('batch-photo-remove','删除照片：'+item.file.name);
    remove.disabled=ui.busy||removingUploadPhoto;
    remove.addEventListener('click',()=>{void removeUploadPhoto(i)});
    row.append(button,remove);list.append(row);
  });
  show('stopQueueBtn',ui.batchRunning);
  $('resetBatchBtn').disabled=ui.busy;
  $('downloadBatchBtn').disabled=ui.busy || !ui.batchItems.some(x=>x.result);
  $('retryFailedBtn').disabled=ui.busy || !ui.batchItems.some(x=>['failed','uncertain'].includes(x.status));
}
function showUploadItem(index,fromBatch=false){
  if(ui.mode!=='upload'||(ui.busy&&!fromBatch)||!ui.batchItems[index])return;
  if(ui.activeUpload>=0&&ui.batchItems[ui.activeUpload]){
    ui.batchItems[ui.activeUpload].notes=$('offlineManualNotes').value;
  }
  ui.activeUpload=index;
  const item=ui.batchItems[index];
  ui.file=item.file;
  updatePreview();
  if(item.result){
    ui.result=item.result;
    showResults(item.result);
    $('reviewNotes').value=item.notes||'';
  }else if(item.error){
    clearResults();failRunning(item.error);
  }else clearResults();
  $('reviewNotes').value=item.notes||'';
  $('offlineManualNotes').value=item.notes||'';
  refreshReviewSaveIndicators();
  renderBatch();updateButton();
  window.EHSOffline?.onBatchChange();
}
async function resetInspection(){
  if(ui.busy)return;
  if(reviewAttachmentPending>0)return;
  if(window.EHSOffline?.hasUnsavedLocal?.()&&!await preserveEvidenceBeforeReplace())return;
  // Explicit end-of-round action. This also clears all reviewer drafts.
  ui.batchItems=[];ui.activeUpload=-1;ui.file=null;ui.stopAfterCurrent=false;
  $('rightsConfirm').checked=false;
  text('uploadName','请选择新的现场图片开始下一轮检查');
  clearResults();updatePreview();renderBatch();updateButton();
  window.EHSOffline?.onReset();
}
async function downloadBatch(){
  if(ui.busy||!ui.batchItems.some(x=>x.result))return;
  if(ui.activeUpload>=0&&ui.batchItems[ui.activeUpload]?.result)
    ui.batchItems[ui.activeUpload].notes=$('reviewNotes').value;
  const payload={product:'EHS Inspector Agent',purpose:'human_review_drafts',
    images:ui.batchItems.map((x,i)=>({
      index:i+1,file_name:x.file.name,status:x.status,error:x.error||null,
      review_draft:x.result?{...x.result,reviewer_draft:makeReviewerDraft(x.result,x.notes)}:null
    }))};
  const blob=new Blob([JSON.stringify(payload,null,2)],{type:'application/json;charset=utf-8'});
  const protection=ui.batchItems.flatMap((item,index)=>item.result&&!hasReviewAttachments(item.result)?
    [{result:item.result,revision:JSON.stringify(payload.images[index].review_draft.reviewer_draft)}]:[]);
  const button=$('downloadBatchBtn');button.disabled=true;
  try{
    const accepted=await EHSExportPreview.download({file:blob,name:'EHS_Inspector_批量审核草案.json',kind:'json',
      note:'预览完整批量审核草案。JSON 包含附件目录，不含附件原件；需要原件时请导出完整证据 ZIP。'});
    if(accepted)protection.forEach(x=>markReviewProtected(x.result,x.revision,'exported'));
  }catch(error){window.alert('JSON 预览或导出失败：'+String(error.message||error));}
  finally{renderBatch();}
}
function visitorReady(){
  return ui.visitorProviders.some(p=>p.id===$('visitorProvider').value) &&
    $('visitorModel').value.trim().length>0 && $('visitorApiKey').value.trim().length>=8;
}
function updateButton(){
  const imageAvailable=ui.mode==='sample' || ui.batchItems.length>0;
  const allowed=ui.mode==='sample' || $('rightsConfirm').checked;
  const isVisitor=ui.providerMode==='visitor';
  const providerReady=isVisitor?visitorReady():Boolean(
    ui.provider&&ui.provider.ready&&ui.defaultModels.includes($('defaultModel').value));
  const isRemote=isVisitor || (ui.provider&&ui.provider.remote);
  const remoteAllowed=!isRemote || $('remoteConsent').checked;
  const pending=ui.mode==='sample'||ui.batchItems.some(x=>x.status==='pending');
  $('analyzeBtn').disabled=ui.statusNeedsAccess || ui.busy || !imageAvailable || !allowed || !remoteAllowed || !providerReady || !pending;
}
function authHeaders(){return ui.accessCode?{'X-Access-Code':ui.accessCode}:{};}
function renderProviderMode(){
  const visitor=ui.providerMode==='visitor';
  $('providerDefault').classList.toggle('active',!visitor);
  $('providerVisitor').classList.toggle('active',visitor);
  $('providerDefault').setAttribute('aria-selected',String(!visitor));
  $('providerVisitor').setAttribute('aria-selected',String(visitor));
  show('visitorApiPanel',visitor);
  show('visitorConnectionPanel',visitor);
  show('defaultApiPanel',!visitor);
  show('remoteConsentRow',visitor || Boolean(ui.provider&&ui.provider.remote));
  if(visitor){
    const preset=ui.visitorProviders.find(p=>p.id===$('visitorProvider').value);
    text('modelName',$('visitorModel').value||'访客自行指定');
    text('deploymentMode',preset?preset.label:'访客自带云端 API');
    text('modelHelp','BYOK：使用访客自己的 API Key；模型是否可用将在分析时确认。');
    text('connectionText','等待访客配置 API');
  } else {
    text('modelName',$('defaultModel').value||ui.provider?.model||'未配置');
    text('deploymentMode',ui.provider?.remote?'服务器调用云端视觉 API':'服务器配置的模型服务');
    text('modelHelp',ui.provider?.message||'服务器默认视觉 API 未配置');
    text('connectionText',ui.provider?.ready?'默认 API 已配置':'默认 API 未配置');
  }
  $('connectionPill').classList.toggle('online',!ui.statusNeedsAccess&&(visitor?visitorReady():Boolean(ui.provider&&ui.provider.ready)));
  if(ui.statusNeedsAccess)text('connectionText','需要登录');
  text('modelMiniPill',visitor?('自带 · '+($('visitorModel').value||'模型'))
    :('模型 · '+($('defaultModel').value||ui.provider?.model||'未配置')));
  updateButton();
}
const presetModelLabels={'gpt-6.1-terra':'GPT-6.1 Terra','gpt-6.1-sol':'GPT-6.1 Sol','gpt-6-astra':'GPT-6 Astra'};
function populateDefaultModels(){
  const select=$('defaultModel');
  const keep=select.value;
  select.replaceChildren();
  ui.defaultModels.forEach(id=>select.append(new Option(presetModelLabels[id]||id,id)));
  if(ui.defaultModels.includes(keep))select.value=keep;
  else if(ui.defaultModels.includes(ui.provider?.model))select.value=ui.provider.model;
  else if(ui.defaultModels.length)select.value=ui.defaultModels[0];
  else select.append(new Option('尚未配置模型',''));
}
function populateProviders(){
  const select=$('visitorProvider');
  const keep=select.value;
  select.replaceChildren(new Option('请选择 API 服务商',''));
  ui.visitorProviders.forEach(p=>select.append(new Option(p.label,p.id)));
  if(ui.visitorProviders.some(p=>p.id===keep))select.value=keep;
  updateProviderHint();
}
function updateProviderHint(){
  const p=ui.visitorProviders.find(x=>x.id===$('visitorProvider').value);
  text('visitorModelHint',p?p.hint:'请选择服务商，然后填写该平台支持图片输入的模型 ID。');
}
async function previewRagSearch(){
  const query=$('ragQuery').value.trim();
  const host=$('ragPreview');host.replaceChildren();
  if(!(ui.sourceRag?.ready||ui.officialRag?.ready)){host.append(elt('p','rag-caption','本机法规库尚未建立。'));return;}
  if(!query){host.append(elt('p','rag-caption','请输入设备、风险或标准关键词。'));return;}
  $('ragSearchBtn').disabled=true;
  try{
    const response=await fetch('/api/law-rag/search?q='+encodeURIComponent(query)+'&limit=6',
      {headers:authHeaders(),cache:'no-store'});
    if(!response.ok)throw new Error('本地检索接口返回 HTTP '+response.status);
    const result=await response.json();
    const refs=Array.isArray(result.references)?result.references:[];
    if(!refs.length){host.append(elt('p','rag-caption','旧报告引用目录无匹配，继续检索官方来源条文。'));}
    host.append(elt('p','rag-caption','匹配 '+refs.length+' 条 · 来自报告引用目录，尚未独立核验'));
    refs.forEach(ref=>{
      const item=elt('div','rag-preview-item');
      item.append(elt('b','',ref.title||'未知来源'));
      item.append(elt('small','',(ref.standard_codes||[]).join('、')+' · '+ref.source_section+' · 段落 '+ref.source_paragraph));
      host.append(item);
    });
    if(ui.officialRag?.ready){
      const official=await fetch('/api/law-corpus/search?q='+encodeURIComponent(query)+'&limit=6',
        {headers:authHeaders(),cache:'no-store'});
      if(!official.ok)throw new Error('条文检索接口返回 HTTP '+official.status);
      const officialData=await official.json();
      const clauses=Array.isArray(officialData.clauses)?officialData.clauses:[];
      host.prepend(elt('p','rag-caption','政府来源条文：'+clauses.length+
        ' 条匹配 · 未经人工版本及适用性复核；旧报告引用：'+refs.length+' 项'));
      clauses.forEach(c=>{
        const item=elt('div','rag-preview-item');
        item.append(elt('b','',(c.title||'法规')+' · '+(c.clause||'')));
        item.append(elt('small','',String(c.text||'').slice(0,1500)));
        const link=elt('a','', '查看政府发布原文');
        link.href=c.official_url||'#'; link.target='_blank';link.rel='noopener noreferrer';
        item.append(link);
        host.append(item);
      });
    }
    if(!refs.length&&!ui.officialRag?.ready){
      host.append(elt('p','rag-caption','未找到明确匹配项；不能据此断定没有适用法规。'));
    }
  }catch(e){
    host.append(elt('p','rag-caption','检索未完成：'+String(e.message||e)));
  }finally{
    $('ragSearchBtn').disabled=ui.busy || !(ui.sourceRag?.ready || ui.officialRag?.ready);
  }
}
function renderRagStatus(){
  const ready=Boolean(ui.sourceRag?.ready || ui.officialRag?.ready);
  $('ragToggle').disabled=ui.busy || !ready;
  $('ragSearchBtn').disabled=ui.busy || !ready;
  if(!ready)$('ragToggle').checked=false;
  else if(!ui.ragPreferenceInitialized){
    // The owner opted to use RAG during analysis; keep manual off choices.
    // If only the old source-title list exists, default remains off.
    $('ragToggle').checked=Boolean(ui.officialRag?.ready);
    ui.ragPreferenceInitialized=true;
  }
  const docs=Number(ui.officialRag?.documents_count)||0;
  const articles=Number(ui.officialRag?.articles_count)||0;
  text('ragInlineCount',ui.officialRag?.ready
    ?'（'+docs+' 部法规 / '+articles+' 条条文）'
    :(ready?'（历史引用目录可用，政府来源待核验）':'（法规库未就绪）'));
  text('ragStatusText',ready
    ? ('官方来源：'+(ui.officialRag?.documents_count||0)+' 部法规、'+
       (ui.officialRag?.articles_count||0)+' 条条文（待人工核验）；预检报告旧目录：'+
       (ui.sourceRag?.references_count||0)+' 项引用')
    : '本机未找到法规库，请由管理员导入合法来源的法规条文。');
}
async function refreshStatus(options={}){
  const login=typeof options.loginCode==='string';
  // An automatic refresh must not cancel a submitted login.
  if(statusController&&!login&&!options.manual)return;
  if(statusController)statusController.abort();
  const seq=++statusSequence,controller=new AbortController(),started=performance.now();
  statusController=controller;
  const candidate=login?options.loginCode:ui.accessCode;
  $('refreshStatus').disabled=true;
  text('connectionText','正在检测');$('connectionPill').classList.remove('online');
  statusOutput('正在检测后端连接和 API 配置……','running');
  const timer=setTimeout(()=>controller.abort(),10000);
  try{
    const resp=await fetch('/api/status',{headers:candidate?{'X-Access-Code':candidate}:{},cache:'no-store',signal:controller.signal});
    if(seq!==statusSequence)return;
    if(resp.status===401){
      requireLogin(candidate?'口令错误或已失效，请重新输入。':'首次访问，请输入口令。');
      statusOutput('检测未通过：需要有效的访问口令 · '+checkStamp(started),'error');
      return;
    }
    if(!resp.ok)throw new Error('HTTP '+resp.status);
    const data=await resp.json();
    if(seq!==statusSequence)return;
    ui.statusNeedsAccess=false;
    ui.accessCode=candidate;writeAccessCode(candidate);
    $('accessInput').value='';text('accessError','');
    show('logoutBtn',Boolean(candidate));
    if(activeDialog==='access'){
      const next=pendingDialog;pendingDialog='';openDialog(next);
    }
    ui.provider=data.vision;
    ui.sourceRag=data.source_reference_rag||{ready:false,references_count:0};
    ui.officialRag=data.official_article_corpus||{ready:false,articles_count:0,documents_count:0};
    ui.defaultModels=Array.isArray(data.default_models)?data.default_models:[];
    ui.visitorProviders=data.visitor_providers||[];
    populateDefaultModels();populateProviders();
    renderProviderMode();renderRagStatus();
    const visitor=ui.providerMode==='visitor';
    const model=visitor?($('visitorModel').value.trim()||'未选择'):$('defaultModel').value||ui.provider?.model||'未选择';
    const configured=visitor?visitorReady():Boolean(ui.provider?.ready&&ui.defaultModels.includes($('defaultModel').value));
    statusOutput('检测完成 · '+checkStamp(started)+'\n后端响应正常；模型：'+model+'\n'+(configured?'API 配置已就绪':'API 配置未就绪')+'；云端模型连通性未验证（本次未发送推理请求）。',configured?'success':'warning');
  }catch(e){
    if(seq!==statusSequence)return;
    const detail=e.name==='AbortError'?'检测超时（10 秒）':String(e.message||e);
    // A transport failure is not an authentication failure. Keep the session code.
    text('connectionText','检测失败');$('connectionPill').classList.remove('online');
    statusOutput('检测失败 · '+checkStamp(started)+'\n'+detail+'；未验证模型服务。','error');
    if(login)text('accessError','无法验证口令：'+detail+'。请稍后重试。');
  }finally{
    clearTimeout(timer);
    if(seq===statusSequence){statusController=null;$('refreshStatus').disabled=ui.busy;}
  }
}
function beginRunning(){
  ui.result=null;
  $('reviewNotes').value=ui.mode==='upload'?(ui.batchItems[ui.activeUpload]?.notes||''):'';
  ui.busy=true;setWorkspacePhase('active');updateButton();show('idleState',false);show('errorState',false);show('completeState',false);show('runningState',true);
  setBadge('模型分析中','pending');text('runningTitle','准备模型请求');
  document.querySelectorAll('.step').forEach(el=>{el.classList.remove('active','done');el.querySelector('.step-state').textContent='未开始';});
}
function updateStep(step,done){
  const node=document.querySelector('.step[data-step="'+step+'"]');if(!node)return;
  node.classList.toggle('active',!done);node.classList.toggle('done',done);
  node.querySelector('.step-state').textContent=done?'已完成':'处理中';
}
function failRunning(message){setWorkspacePhase('active');show('runningState',false);show('errorState',true);text('errorText',message);setBadge('分析失败','failure');}
function eventHandler(event){
  window.EHSOffline?.onProgress(event);
  if(event.event==='stage'){
    text('runningTitle',event.label);updateStep(event.step,false);
  }else if(event.event==='stage_done'){
    updateStep(event.step,true);
  }else if(event.event==='progress'){
    text('runningTitle','专业检查进度 '+event.current+'/'+event.total);
  }else if(event.event==='partial_error'){
    text('runningTitle','部分检查未完成，正在继续其他项目');
  }else if(event.event==='result'){
    ui.result=event.data;showResults(ui.result);
  }else if(event.event==='error'){
    failRunning(event.message||'模型分析中断');
  }
}
function lockAnalysisInputs(busy){
  for(const id of ['modeSample','modeUpload','uploadInput','rightsConfirm','providerDefault',
                   'providerVisitor','defaultModel','visitorProvider','visitorModel',
                   'visitorApiKey','remoteConsent','refreshStatus','ragToggle']){
    $(id).disabled=busy;
  }
  document.querySelectorAll('.sample-tile').forEach(el=>el.disabled=busy);
}
function analysisOptions(){
  return {
    providerMode:ui.providerMode,
    responseLanguage:'zh',
    defaultModel:$('defaultModel').value,
    visitorId:$('visitorProvider').value,
    visitorModel:$('visitorModel').value.trim(),
    visitorKey:$('visitorApiKey').value.trim(),
    remoteConsent:$('remoteConsent').checked,
    rightsConfirmed:$('rightsConfirm').checked,
    lawRagEnabled:Boolean(ui.sourceRag?.ready||ui.officialRag?.ready)&&$('ragToggle').checked
  };
}
async function analyzeOne(options){
  beginRunning();
  const data=new FormData();
  if(ui.mode==='sample')data.append('sample_id',ui.sampleId);
  else {
    data.append('image',ui.file,ui.file.name);
    data.append('rights_confirmed',String(options.rightsConfirmed));
  }
   data.append('remote_consent',String(options.remoteConsent));
   data.append('law_rag_enabled',String(options.lawRagEnabled));
  data.append('provider_mode',options.providerMode);
  data.append('response_language',options.responseLanguage);
  if(options.providerMode==='default')data.append('default_model',options.defaultModel);
  if(options.providerMode==='visitor'){
    data.append('visitor_provider_id',options.visitorId);
    data.append('visitor_model',options.visitorModel);
    data.append('visitor_api_key',options.visitorKey);
  }
  let failure='';
  try{
    const response=await fetch('/api/analyze',{method:'POST',headers:authHeaders(),body:data});
    if(response.status===401){
      requireLogin('登录已失效，请重新登录后手动分析。');ui.stopAfterCurrent=true;
      throw new Error('访问口令已失效；本次请求未通过站点认证。');
    }
    if(!response.ok){
      let m='请求失败（HTTP '+response.status+'）';
      try{const j=await response.json();m=String(j.detail||m);}catch(e){}
      throw new Error(m);
    }
    if(!response.body)throw new Error('浏览器不支持流式读取。');
    const reader=response.body.getReader();const decoder=new TextDecoder();let buffer='';
    const handle=(evt)=>{
      if(evt.event==='error'){
        failure=String(evt.message||'模型分析失败')+(evt.error_code?' ['+evt.error_code+']':'');
      }else eventHandler(evt);
    };
    while(true){
      const {value,done}=await reader.read();
      if(done)break;
      buffer+=decoder.decode(value,{stream:true});
      let pos;
      while((pos=buffer.indexOf('\n'))>=0){
        const line=buffer.slice(0,pos).trim();buffer=buffer.slice(pos+1);
        if(line)handle(JSON.parse(line));
      }
    }
    buffer+=decoder.decode();
    if(buffer.trim())handle(JSON.parse(buffer));
    if(failure)throw new Error(failure);
    if(!ui.result)throw new Error('模型没有返回完整结果');
    return {ok:true,result:ui.result};
  }catch(e){
    const message='分析未完成：'+String(e.message||e);
    failRunning(message);
    return {ok:false,error:message};
  }
}
async function analyze(){
  if(ui.statusNeedsAccess){requireLogin();return;}
  if(ui.busy || (ui.providerMode==='default'&&!ui.provider?.ready) || (ui.providerMode==='visitor'&&!visitorReady()))return;
  if(ui.mode==='upload'&&(!ui.batchItems.length||!$('rightsConfirm').checked))return;
  if(!$('remoteConsent').checked && (ui.providerMode==='visitor'||ui.provider?.remote))return;
  const options=analysisOptions();
  const batching=ui.mode==='upload';
  const indices=batching?ui.batchItems.map((item,i)=>item.status==='pending'?i:-1).filter(i=>i>=0):[-1];
  if(!indices.length)return;
  ui.busy=true;ui.batchRunning=batching;ui.stopAfterCurrent=false;
  setWorkspacePhase('active');
  text('stopQueueBtn','当前图片结束后停止剩余任务');
  lockAnalysisInputs(true);renderBatch();updateButton();
  try{
    if(batching && !(await window.EHSOffline?.beforeRun()))return;
    if(!navigator.onLine){failRunning('设备离线，未发送模型请求。请联网后手动重试。');return;}
    for(const index of indices){
      if(ui.stopAfterCurrent)break;
      if(batching){
        showUploadItem(index,true);
        ui.batchItems[index].status='running';
        ui.batchItems[index].error='';
        ui.batchItems[index].result=null;
        renderBatch();
        try {await window.EHSOffline?.beforePaidRequest();}
        catch(e){
          ui.batchItems[index].status='pending';
          failRunning('本机保存失败，未发送模型请求：'+String(e.message||e));
          renderBatch();break;
        }
      }
      const outcome=await analyzeOne(options);
      if(batching){
        const item=ui.batchItems[index];
        item.status=outcome.ok?'done':'uncertain';
        item.result=outcome.ok?outcome.result:null;
        item.error=outcome.ok?'':outcome.error;
        renderBatch();
        const persisted=await window.EHSOffline?.saveNow();
        if(persisted===false){ui.stopAfterCurrent=true;failRunning('本机持久化失败，请导出 ZIP 备份后再继续。');break;}
      }
    }
  }finally{
    ui.busy=false;ui.batchRunning=false;ui.stopAfterCurrent=false;
    lockAnalysisInputs(false);
    setWorkspacePhase((!$('idleState').classList.contains('hidden') &&
      $('errorState').classList.contains('hidden'))?'idle':'active');
    if(options.providerMode==='visitor')$('visitorApiKey').value='';
    $('remoteConsent').checked=false;
     renderBatch();renderProviderMode();renderRagStatus();
  }
}
function elt(tag,classname,t){const node=document.createElement(tag);if(classname)node.className=classname;if(t!==undefined)node.textContent=String(t??'');return node;}
function appendLine(parent,label,value){ if(!value)return;const p=elt('p');p.append(elt('span','',label+'：'));p.append(document.createTextNode(String(value)));parent.append(p);}
function renderTags(containerId,values,mapper){const c=$(containerId);c.replaceChildren();(values||[]).forEach(v=>c.append(elt('span','tag',mapper?mapper(v):v)));
 if(!values||!values.length)c.append(elt('span','empty','未能明确归类'));}
function renderRagResults(data){
  const info=data.law_reference_rag||{};
  show('ragResultSection',Boolean(info.enabled));
  const host=$('ragMatches');host.replaceChildren();
  if(!info.enabled)return;
  const refs=Array.isArray(info.references)?info.references:[];
  const official=(data.official_law_articles&&Array.isArray(data.official_law_articles.articles))
    ?data.official_law_articles.articles:[];
  official.forEach((ref,i)=>{
    const card=elt('div','check-card');
    card.append(elt('h4','',(i+1)+'. '+ref.title+' · '+ref.clause));
    appendLine(card,'政府来源原文',String(ref.text||'').slice(0,2200));
    appendLine(card,'核验状态','来源已抓取；条文适用性、有效版本仍待人工核验');
    const link=elt('a','','查看官方页面');
    link.href=ref.official_url||'#'; link.target='_blank';link.rel='noopener noreferrer';
    card.append(link);host.append(card);
  });
  const totalCited=(data.official_law_articles?.model_selected_checks||0);
  text('ragResultSummary',
    '本次发送至模型的政府来源条文 '+official.length+' 条；其中 '+totalCited+
    ' 个检查项得到RAG引用候选。另有旧报告标题线索 '+refs.length+
    ' 项。全部需人工核验版本和适用性，不能据此直接认定违法。');
  if(!refs.length&&!official.length){
    host.append(elt('div','empty','此图未匹配到明确的法规参考条目；不得据此推断没有适用标准。'));
    return;
  }
  refs.forEach((ref,i)=>{
    const card=elt('div','check-card');
    card.append(elt('h4','',(official.length+i+1)+'. '+String(ref.title||'未命名依据')));
    appendLine(card,'原文位置',String(ref.source_section||'')+' · 段落 '+String(ref.source_paragraph||''));
    appendLine(card,'标准编号',(ref.standard_codes||[]).join('、'));
    appendLine(card,'源文引用',ref.source_excerpt||'');
    appendLine(card,'核验状态','源报告引用，尚未独立核验');
    host.append(card);
  });
}
// Reviewer drafts are separate from the model's original checklist results.
// Each draft belongs to exactly one result object and one check_id.
// Structured reviewer drafts, with original attachments kept only in local memory/IndexedDB.
const REVIEWABLE=['abnormal_visible','insufficient_evidence','no_abnormality_visible'];
const REVIEW_STATES={pending:'尚未复核',confirmed:'认可 AI 判断',corrected:'修正 AI 判断',rejected:'不认可 AI 判断',uncertain:'需进一步核查'};
const RISK_LEVELS={unset:'未评定',low:'低',medium:'中',high:'高',very_high:'很高'};
let reviewAttachmentPending=0;
const REVIEW_COLORS=['#253b34','#b73532','#2563b4','#247b50','#b66c1c','#8152a1'];
const MARK_COLORS=['#d23d32','#e3a52b','#18784e','#2769c4','#ffffff','#212121'];
const EVIDENCE_MAX_FILE=20*1024*1024,EVIDENCE_MAX_BYTES=96*1024*1024,EVIDENCE_MAX_COUNT=24;
function reviewString(v,max=8000){return typeof v==='string'?v.slice(0,max):'';}
function safeReviewColor(value){
  const s=String(value||'').trim();
  return /^(#[0-9a-f]{3}(?:[0-9a-f]{3})?|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\))$/i.test(s)?s:'';
}
// CSP deliberately prevents inline CSS parsing in HTML fragments. Read only
// explicitly permitted declarations, then assign individual CSSOM properties.
function allowedReviewStyles(node){
  const values={};
  for(const part of (node.getAttribute('style')||'').split(';')){
    const colon=part.indexOf(':');if(colon<0)continue;
    const key=part.slice(0,colon).trim().toLowerCase(),value=part.slice(colon+1).trim();
    if(['color','background-color','font-weight','font-style','text-decoration','text-decoration-line'].includes(key))values[key]=value;
  }
  const style={};
  const color=safeReviewColor(values.color||node.getAttribute('color')),bg=safeReviewColor(values['background-color']);
  if(color)style.color=color;if(bg)style.backgroundColor=bg;
  if(['bold','700','600'].includes(values['font-weight']))style.fontWeight='bold';
  if(values['font-style']==='italic')style.fontStyle='italic';
  const decoration=values['text-decoration-line']||values['text-decoration']||'';
  if(/^(underline|line-through|underline line-through|line-through underline)$/.test(decoration))style.textDecorationLine=decoration;
  return style;
}
function restoreReviewStyles(root){
  root.querySelectorAll('[style]').forEach(node=>{
    const style=allowedReviewStyles(node);
    const pairs=Object.entries(style);
    // Native editing can create a style attribute which CSP refuses to apply.
    // Reapply allowed properties through CSSOM, retaining the existing nodes,
    // selection and native undo history. Avoid rewriting already valid CSS.
    if(pairs.length&&node.style.length===pairs.length&&pairs.every(([key,value])=>node.style[key]===value))return;
    node.removeAttribute('style');
    for(const [key,value] of pairs)node.style[key]=value;
  });
}
// Never render pasted or restored arbitrary HTML. Keep only text/format tags
// and a narrow style whitelist; strip all attributes, URLs and active elements.
function sanitizeReviewHTML(raw){
  const source=document.createElement('template');source.innerHTML=reviewString(raw,100000);
  const clean=document.createElement('div');
  const allowed=new Set(['B','STRONG','I','EM','U','S','STRIKE','BR','DIV','P','UL','OL','LI','SPAN','FONT','MARK']);
  const skip=new Set(['SCRIPT','STYLE','IFRAME','OBJECT','EMBED','SVG','MATH','TEMPLATE','NOSCRIPT','LINK','META']);
  function copy(node,parent,depth){
    if(depth>40)return;
    if(node.nodeType===Node.TEXT_NODE){parent.append(document.createTextNode(node.textContent));return;}
    if(node.nodeType!==Node.ELEMENT_NODE||skip.has(node.tagName))return;
    let target=parent;
    if(allowed.has(node.tagName)){
      target=document.createElement(node.tagName==='FONT'?'span':node.tagName.toLowerCase());
      for(const [key,value] of Object.entries(allowedReviewStyles(node)))target.style[key]=value;
      parent.append(target);
    }
    for(const child of node.childNodes)copy(child,target,depth+1);
  }
  for(const child of source.content.childNodes)copy(child,clean,0);
  return clean.innerHTML;
}
function plainReviewHTML(text){const el=document.createElement('div');el.textContent=reviewString(text);return el.innerHTML.replace(/\r?\n/g,'<br>');}
function reviewableIds(result){
  const rows=Array.isArray(result?.guided_results)?result.guided_results:[];
  const known=new Set((Array.isArray(result?.checks)?result.checks:[]).map(c=>String(c.id)));
  return [...new Set(rows.filter(x=>x&&REVIEWABLE.includes(x.status)&&known.has(String(x.check_id))).map(x=>String(x.check_id)))];
}
function normalizeAttachment(x,includeFiles){
  if(!x||!(/^[a-zA-Z0-9-]{1,80}$/.test(String(x.id||''))))return null;
  const file=x.file instanceof Blob?x.file:null;
  const metadata={id:String(x.id),original_name:reviewString(x.original_name,255),mime_type:reviewString(x.mime_type,120),
    bytes:Number(x.bytes)||0,sha256:reviewString(x.sha256,64),added_at:reviewString(x.added_at,40),
    last_modified:Number(x.last_modified)||0,kind:x.kind==='photo'?'photo':'document'};
  return includeFiles?{...metadata,file}:metadata;
}
function normalizeMarks(value){
  const point=p=>({x:Math.max(0,Math.min(1,Number(p?.x)||0)),y:Math.max(0,Math.min(1,Number(p?.y)||0))});
  return (Array.isArray(value)?value:[]).filter(x=>x&&['rect','ellipse','arrow','pen','text'].includes(x.type)).slice(0,60).map(x=>{
    const shape={type:x.type,color:MARK_COLORS.includes(x.color)?x.color:MARK_COLORS[0],a:point(x.a),b:point(x.b)};
    if(x.type==='text')shape.text=reviewString(x.text,120);
    if(x.type==='pen')shape.points=(Array.isArray(x.points)?x.points:[]).slice(0,600).map(point);
    return shape;
  });
}
function normalizeReview(x,id,includeFiles=false){
  const state=Object.hasOwn(REVIEW_STATES,x?.decision)?x.decision:'pending';
  const risk=Object.hasOwn(RISK_LEVELS,x?.risk_level)?x.risk_level:'unset';
  const text=reviewString(x?.manual_notes);
  return {check_id:id,decision:state,manual_notes:text,
    rich_html:typeof x?.rich_html==='string'?sanitizeReviewHTML(x.rich_html):plainReviewHTML(text),
    legal_basis:reviewString(x?.legal_basis),risk_level:risk,rectification:reviewString(x?.rectification),
    deadline:/^\d{4}-\d{2}-\d{2}$/.test(x?.deadline||'')?x.deadline:'',
    reviewer:reviewString(x?.reviewer,120),updated_at:reviewString(x?.updated_at,40),
    citations:(Array.isArray(x?.citations)?x.citations:[]).filter(Boolean).slice(0,30).map(c=>({
      source_id:reviewString(c.source_id,200),title:reviewString(c.title,500),clause:reviewString(c.clause,200),
      text:reviewString(c.text,6000),official_url:/^https:\/\//i.test(c.official_url||'')?reviewString(c.official_url,1500):'',
      source_kind:c.source_kind==='historical_reference'?'historical_reference':'official_candidate',applicability:'HUMAN_REVIEW_REQUIRED'})),
    measurements:(Array.isArray(x?.measurements)?x.measurements:[]).filter(Boolean).slice(0,20).map(m=>({
      name:reviewString(m.name,200),value:reviewString(m.value,200),unit:reviewString(m.unit,80),conditions:reviewString(m.conditions,1000)})),
    attachments:(Array.isArray(x?.attachments)?x.attachments:[]).slice(0,EVIDENCE_MAX_COUNT).map(v=>normalizeAttachment(v,includeFiles)).filter(Boolean),
    annotations:normalizeMarks(x?.annotations)};
}
function guidedReviewEntries(result,includeFiles=false){
  const entries=result?.reviewer_draft?.guided_item_reviews;
  if(!Array.isArray(entries))return [];
  const ids=new Set(reviewableIds(result)),seen=new Set();
  return entries.filter(x=>x&&ids.has(String(x.check_id))&&!seen.has(String(x.check_id))&&seen.add(String(x.check_id)))
    .map(x=>normalizeReview(x,String(x.check_id),includeFiles));
}
function reviewStats(result){
  const ids=reviewableIds(result),counts={pending:0,confirmed:0,corrected:0,rejected:0,uncertain:0};
  const map=new Map(guidedReviewEntries(result).map(x=>[x.check_id,x]));
  ids.forEach(id=>counts[map.get(id)?.decision||'pending']++);
  return {total:ids.length,reviewed:counts.confirmed+counts.corrected+counts.rejected+counts.uncertain,
    decided:counts.confirmed+counts.corrected+counts.rejected,...counts};
}
function makeReviewerDraft(result,notes){
  return {manual_notes:String(notes||''),guided_item_reviews:guidedReviewEntries(result),
    review_statistics:reviewStats(result),status:'UNVERIFIED_USER_DRAFT',needs_professional_confirmation:true};
}
function updateReviewSummary(data){
  const host=$('manualReviewSummary');if(!host)return;
  const s=reviewStats(data);host.replaceChildren();
  const title=elt('div','review-progress-title','已记录复核 '+s.reviewed+' / '+s.total+' 项 · 已作判断 '+s.decided+' 项');
  const progress=elt('progress','review-progress');progress.max=Math.max(1,s.total);progress.value=s.reviewed;
  progress.setAttribute('aria-label','逐项复核进度');
  const counts=elt('div','review-summary-counts');
  for(const [key,label] of Object.entries(REVIEW_STATES))counts.append(elt('span','review-count review-'+key,label+' '+s[key]));
  host.append(title,progress,counts,elt('small','','仅统计可见异常、证据不足、所拍范围未见异常；待进一步核查不代表结案。风险等级及整改意见由人工填写。'));
}
function hasReviewAttachments(result){return guidedReviewEntries(result).some(x=>x.attachments.length>0);}
function refreshReviewSaveIndicators(){
  if(!ui.result)return;
  const revision=reviewRevision(ui.result,$('reviewNotes').value),saved=reviewProtection.get(ui.result)||{};
  const kind=saved.saved===revision?'saved':saved.exported===revision?'exported':ui.mode==='upload'?($('localStoreStatus')?.dataset.kind==='error'?'error':'pending'):'draft';
  const label={saved:'已保存到本机',exported:'已生成导出文件',pending:'待本机保存（见存储状态）',error:'本机保存失败 · 请导出 ZIP',draft:'本轮草案 · 请导出'}[kind];
  document.querySelectorAll('#guidedFindings .guided-review-hint').forEach(el=>{el.textContent=label;el.dataset.kind=kind});
}
function attachmentUsage(data){
  const results=ui.mode==='upload'?ui.batchItems.map(i=>i.result).filter(Boolean):[];
  if(!results.includes(data))results.push(data);
  const files=results.flatMap(r=>guidedReviewEntries(r).flatMap(e=>e.attachments));
  return {count:files.length,bytes:files.reduce((n,x)=>n+x.bytes,0)};
}
async function digestBlob(blob){
  const bytes=await blob.arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(x=>x.toString(16).padStart(2,'0')).join('');
}
function fileDownload(blob,name){
  const url=URL.createObjectURL(blob),a=elt('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
}
function labeledControl(parent,label,control){
  const row=elt('label','review-control');row.append(elt('span','',label),control);parent.append(row);return control;
}
function reviewSelect(values,value){
  const s=elt('select','review-select');
  for(const [key,label] of Object.entries(values))s.append(new Option(label,key));
  s.value=value;return s;
}
function reviewInput(value,placeholder,type='text'){
  const input=elt('input','review-control-input');input.type=type;input.value=value||'';input.placeholder=placeholder||'';return input;
}
function reviewTextarea(value,placeholder,rows=2){
  const t=elt('textarea','review-control-input');t.rows=rows;t.value=value||'';t.maxLength=8000;t.placeholder=placeholder;return t;
}
function reviewButton(label,fn,title=''){
  const b=elt('button','review-tool-button',label);b.type='button';b.title=title||label;b.addEventListener('click',fn);return b;
}
function reviewDetails(parent,label){
  const d=elt('details','review-extra');d.append(elt('summary','',label));const body=elt('div','review-extra-body');d.append(body);parent.append(d);return body;
}
function appendGuidedReview(card,data,checkId){
  const id=String(checkId),fieldId='guidedReview-'+id;
  let draft=guidedReviewEntries(data,true).find(x=>x.check_id===id)||normalizeReview({},id,true);
  const field=elt('div','guided-review-field');field.dataset.checkId=id;
  const heading=elt('div','guided-review-heading'),label=elt('label','guided-review-label','人工复核'),hint=elt('span','guided-review-hint','本轮草案');
  label.htmlFor=fieldId;heading.append(label,hint);field.append(heading);
  // Commit only to the original, currently displayed result; leave AI evidence intact.
  const live=()=>ui.result===data&&field.isConnected;
  const commit=patch=>{
    if(!live())return false;
    draft=normalizeReview({...draft,...patch,updated_at:new Date().toISOString()},id,true);
    const entries=guidedReviewEntries(data,true).filter(x=>x.check_id!==id);entries.push(draft);
    data.reviewer_draft={...makeReviewerDraft(data,$('reviewNotes').value),guided_item_reviews:entries};
    data.reviewer_draft.review_statistics=reviewStats(data);
    updateReviewSummary(data);refreshReviewSaveIndicators();window.EHSOffline?.onGuidedReviewChange();
    return true;
  };
  const decisionRow=elt('div','review-decision-row');
  const decision=labeledControl(decisionRow,'复核结果',reviewSelect(REVIEW_STATES,draft.decision));
  const risk=labeledControl(decisionRow,'人工风险等级',reviewSelect(RISK_LEVELS,draft.risk_level));
  decision.addEventListener('change',()=>commit({decision:decision.value}));
  risk.addEventListener('change',()=>commit({risk_level:risk.value}));
  field.append(decisionRow);
  const editor=elt('div','guided-review-input review-rich-editor');
  editor.id=fieldId;editor.dataset.checkId=id;editor.contentEditable='true';editor.setAttribute('role','textbox');editor.setAttribute('aria-multiline','true');editor.setAttribute('aria-label','人工复核意见 '+id);editor.dataset.placeholder='填写实际核验结果、修正意见及理由……';
  editor.innerHTML=sanitizeReviewHTML(draft.rich_html);restoreReviewStyles(editor);
  const shell=elt('div','review-editor-shell');
  const toolbar=elt('div','review-format-toolbar');toolbar.setAttribute('role','toolbar');toolbar.setAttribute('aria-label','复核意见格式');
  const palette=elt('div','review-color-palette hidden');
  const paletteTitle=elt('div','review-palette-title');
  const swatchRow=elt('div','review-swatches');
  const paletteActions=elt('div','review-palette-actions');
  const paletteHint=elt('small','review-palette-hint','选中文字后应用；未选中文字时，接下来输入的文字使用所选样式。');
  palette.append(paletteTitle,swatchRow,paletteActions,paletteHint);
  let selection=null,paletteKind='',lastColor='#314d44',lastHighlight='#fff0b3';
  const captureSelection=()=>{
    const s=window.getSelection();
    if(s?.rangeCount&&editor.contains(s.anchorNode)&&editor.contains(s.focusNode))selection=s.getRangeAt(0).cloneRange();
  };
  function restoreSelection(){
    const s=window.getSelection();
    const range=s?.rangeCount?s.getRangeAt(0):null;
    // Do not reset an already focused caret: Chromium stores pending styles
    // at that caret (for example setting red before typing the first character).
    if(document.activeElement===editor&&range&&editor.contains(range.commonAncestorContainer)&&
      (!selection||(range.startContainer===selection.startContainer&&range.startOffset===selection.startOffset&&range.endContainer===selection.endContainer&&range.endOffset===selection.endOffset)))return;
    editor.focus({preventScroll:true});
    try{
      if(selection&&editor.contains(selection.commonAncestorContainer)){
        s.removeAllRanges();s.addRange(selection);
      }else{
        const r=document.createRange();r.selectNodeContents(editor);r.collapse(false);
        s.removeAllRanges();s.addRange(r);
      }
    }catch{
      const r=document.createRange();r.selectNodeContents(editor);r.collapse(false);
      s.removeAllRanges();s.addRange(r);
    }
  }
  function saveEditor(){
    // Repaint native formatting immediately, not merely after a reload.
    restoreReviewStyles(editor);
    const plain=reviewString(editor.innerText,8000);
    if(editor.innerText.length>8000){editor.textContent=plain;selection=null;}
    const rich=sanitizeReviewHTML(editor.innerHTML);
    if(plain!==draft.manual_notes||rich!==draft.rich_html)commit({manual_notes:plain,rich_html:rich});
  }
  const formatButtons=new Map();
  function updateToolbarState(){
    if(document.activeElement!==editor)return;
    for(const [cmd,button] of formatButtons){
      if(['bold','italic','underline','strikeThrough','insertUnorderedList','insertOrderedList'].includes(cmd)){
        try{button.setAttribute('aria-pressed',String(document.queryCommandState(cmd)));}catch{}
      }
    }
  }
  function command(name,value=null){
    restoreSelection();
    if(!['undo','redo'].includes(name))document.execCommand('styleWithCSS',false,true);
    document.execCommand(name,false,value);
    saveEditor();captureSelection();updateToolbarState();
  }
  // Fixed local SVG paths, no external assets or untrusted markup.
  const iconPaths={
    undo:['M9 14 4 9l5-5','M4 9h10a5 5 0 0 1 0 10h-2'],
    redo:['m15 14 5-5-5-5','M20 9H10a5 5 0 0 0 0 10h2'],
    bold:['M7 4h7a4 4 0 0 1 0 8H7z','M7 12h8a4 4 0 0 1 0 8H7z'],
    italic:['M11 4h9','M4 20h9','M15 4 9 20'],
    underline:['M6 4v8a6 6 0 0 0 12 0V4','M4 21h16'],
    strikeThrough:['M17 6c-1.2-1.3-3-2-5-2-3 0-5 1.5-5 4 0 1.5 1.3 2.7 4 3.5','M5 12h14','M7 18c1.3 1.4 3 2 5 2 3 0 5-1.5 5-4 0-1.2-.6-2.2-2-3'],
    insertUnorderedList:['M8 6h13','M8 12h13','M8 18h13','M3 6h.01','M3 12h.01','M3 18h.01'],
    insertOrderedList:['M10 6h11','M10 12h11','M10 18h11','M3 4h2v4','M3 10c4-1 4 1 0 4h4','M3 17h3l-1 2 2 1'],
    removeFormat:['M5 5h14','M12 5v8','m4 19 16-15','M17 19h4'],
    foreColor:['m5 16 7-12 7 12','M8 12h8'],
    hiliteColor:['m7 13 8-8 4 4-8 8z','m7 13-3 5h6l1-1','m13 7 4 4']
  };
  const ns='http://www.w3.org/2000/svg';
  function svgIcon(key){
    const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.8');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');
    for(const path of iconPaths[key]){
      const p=document.createElementNS(ns,'path');p.setAttribute('d',path);svg.append(p);
    }
    return svg;
  }
  function tool(caption,cmd,fn){
    const b=elt('button','review-icon-button');b.type='button';b.title=caption;b.setAttribute('aria-label',caption);b.dataset.command=cmd;b.append(svgIcon(cmd));
    b.addEventListener('pointerdown',e=>{captureSelection();e.preventDefault()});
    b.addEventListener('click',fn);return b;
  }
  function toolGroup(items){
    const g=elt('div','review-tool-group');
    for(const [caption,cmd] of items){
      const b=tool(caption,cmd,()=>{closePalette();command(cmd)});
      formatButtons.set(cmd,b);g.append(b);
    }
    toolbar.append(g);
  }
  const colorGroup=elt('div','review-tool-group');
  const colorButton=tool('文字颜色','foreColor',()=>togglePalette('foreColor'));
  const highlightButton=tool('文字高亮（只标记文字）','hiliteColor',()=>togglePalette('hiliteColor'));
  const colorBar=elt('span','review-color-bar'),highlightBar=elt('span','review-color-bar');
  colorButton.append(colorBar);highlightButton.append(highlightBar);
  for(const b of [colorButton,highlightButton]){
    b.classList.add('review-color-button');b.setAttribute('aria-expanded','false');
    const chevron=elt('span','review-color-chevron');b.append(chevron);
  }
  function updateSwatchBars(){
    colorBar.style.backgroundColor=lastColor;highlightBar.style.backgroundColor=lastHighlight==='transparent'?'transparent':lastHighlight;
    highlightBar.classList.toggle('is-clear',lastHighlight==='transparent');
  }
  function closePalette(){
    paletteKind='';palette.classList.add('hidden');
    colorButton.setAttribute('aria-expanded','false');highlightButton.setAttribute('aria-expanded','false');
  }
  function applyColor(kind,value){
    if(kind==='foreColor'){if(!safeReviewColor(value))return;lastColor=value;}
    else{if(value!=='transparent'&&!safeReviewColor(value))return;lastHighlight=value;}
    closePalette();updateSwatchBars();command(kind,value);
  }
  function togglePalette(kind){
    if(paletteKind===kind){closePalette();return;}
    paletteKind=kind;
    const isText=kind==='foreColor';
    colorButton.setAttribute('aria-expanded',String(isText));highlightButton.setAttribute('aria-expanded',String(!isText));
    paletteTitle.textContent=isText?'文字颜色':'文字高亮 · 不改变编辑框背景';
    swatchRow.replaceChildren();paletteActions.replaceChildren();
    const colors=isText?[['默认','#314d44'],['黑','#222222'],['红','#b73532'],['蓝','#2563b4'],['绿','#247b50'],['橙','#b66c1c'],['紫','#8152a1']]:
      [['黄','#fff0b3'],['红','#ffe6e0'],['蓝','#dceaff'],['绿','#dff1e6'],['紫','#eadff6'],['橙','#ffe3c1']];
    for(const [name,value] of colors){
      const swatch=elt('button','review-swatch');swatch.type='button';swatch.dataset.color=value;swatch.style.backgroundColor=value;
      swatch.title=name;swatch.setAttribute('aria-label',name+'色');
      swatch.addEventListener('pointerdown',e=>{captureSelection();e.preventDefault()});
      swatch.addEventListener('click',()=>applyColor(kind,value));
      swatchRow.append(swatch);
    }
    const clear=reviewButton(isText?'恢复默认颜色':'取消高亮',()=>applyColor(kind,isText?'#314d44':'transparent'));
    clear.addEventListener('pointerdown',e=>{captureSelection();e.preventDefault()});
    const customLabel=elt('label','review-custom-color','自定义');
    const custom=reviewInput(isText?lastColor:lastHighlight==='transparent'?'#fff0b3':lastHighlight,'','color');
    custom.setAttribute('aria-label',isText?'自定义文字颜色':'自定义文字高亮');custom.title='选择自定义颜色';
    custom.addEventListener('pointerdown',captureSelection);
    custom.addEventListener('change',()=>applyColor(kind,custom.value));
    customLabel.append(custom);paletteActions.append(clear,customLabel);
    palette.classList.remove('hidden');
  }
  toolGroup([['撤销','undo'],['重做','redo']]);
  toolGroup([['粗体','bold'],['斜体','italic'],['下划线','underline'],['删除线','strikeThrough']]);
  colorGroup.append(colorButton,highlightButton);toolbar.append(colorGroup);
  toolGroup([['项目符号','insertUnorderedList'],['编号','insertOrderedList'],['清除格式','removeFormat']]);
  updateSwatchBars();
  shell.addEventListener('keydown',e=>{if(e.key==='Escape'&&paletteKind){closePalette();restoreSelection();e.stopPropagation()}});
  editor.addEventListener('pointerdown',closePalette);
  editor.addEventListener('focus',updateToolbarState);
  editor.addEventListener('keyup',updateToolbarState);
  editor.addEventListener('mouseup',updateToolbarState);
  editor.addEventListener('keyup',captureSelection);editor.addEventListener('mouseup',captureSelection);
  editor.addEventListener('input',()=>{captureSelection();saveEditor()});
  editor.addEventListener('paste',e=>{e.preventDefault();document.execCommand('insertText',false,(e.clipboardData?.getData('text/plain')||'').slice(0,8000));saveEditor()});
  editor.addEventListener('drop',e=>e.preventDefault());
  editor.addEventListener('blur',()=>{captureSelection();if(live()&&ui.mode==='upload')void window.EHSOffline?.saveNow();});
  shell.append(toolbar,palette,editor);field.append(shell);
  const meta=elt('div','review-decision-row');
  const reviewer=labeledControl(meta,'复核人员',reviewInput(draft.reviewer,'姓名 / 工号'));
  reviewer.maxLength=120;reviewer.addEventListener('input',()=>commit({reviewer:reviewer.value}));
  const stamp=elt('div','review-update-time',draft.updated_at?'最近编辑：'+new Date(draft.updated_at).toLocaleString('zh-CN'):'尚无编辑记录');
  const timeUpdate=()=>{stamp.textContent=draft.updated_at?'最近编辑：'+new Date(draft.updated_at).toLocaleString('zh-CN'):'尚无编辑记录'};
  field.addEventListener('input',timeUpdate);field.addEventListener('change',timeUpdate);field.append(meta,stamp);
  const legal=reviewDetails(field,'法规依据与整改建议');
  const basis=labeledControl(legal,'法规及专业判断依据',reviewTextarea(draft.legal_basis,'填写适用法规、条款、适用条件及判断理由……',3));
  basis.addEventListener('input',()=>commit({legal_basis:basis.value}));
  const citeList=elt('div','review-citation-list');
  function renderCitations(){
    citeList.replaceChildren();
    draft.citations.forEach((c,i)=>{
      const row=elt('div','review-citation-row');row.append(elt('span','',c.title+' '+c.clause+'（待核验）'));
      if(c.official_url){const a=elt('a','','原文');a.href=c.official_url;a.target='_blank';a.rel='noopener noreferrer';row.append(a);}
      row.append(reviewButton('移除',()=>{commit({citations:draft.citations.filter((_,j)=>j!==i)});renderCitations();timeUpdate()}));citeList.append(row);
    });
  }
  function addCitation(c,kind){
    const src={source_id:c.source_id||'',title:c.title||'',clause:c.clause||'',text:c.text||c.source_excerpt||'',official_url:c.official_url||'',source_kind:kind};
    if(draft.citations.some(x=>x.source_id===src.source_id&&x.title===src.title&&x.clause===src.clause))return;
    if(draft.citations.length>=30){window.alert('每项最多引用 30 条');return;}
    if(commit({citations:[...draft.citations,src]})){renderCitations();timeUpdate();}
  }
  legal.append(citeList);
  const current=(data.guided_results||[]).find(x=>String(x.check_id)===id);
  const candidates=Array.isArray(current?.rag_citations)?current.rag_citations:[];
  if(candidates.length){
    const row=elt('div','review-inline-actions');
    const choose=elt('select','review-select');choose.append(new Option('选择本项 RAG 候选条文',''));
    candidates.forEach((c,i)=>choose.append(new Option((c.title||'法规')+' '+(c.clause||''),String(i))));
    row.append(choose,reviewButton('插入引用',()=>{if(choose.value!=='')addCitation(candidates[Number(choose.value)],'official_candidate')}));legal.append(row);
  }
  const searchRow=elt('div','review-inline-actions'),query=reviewInput('','检索法规名称 / 条款 / 关键词'),searchResults=elt('div','review-law-results');
  const search=reviewButton('检索法规',async()=>{
    if(!query.value.trim())return;const q=query.value.trim();search.disabled=true;searchResults.textContent='正在检索本地法规库……';
    try{
      const official=ui.officialRag?.ready,legacy=ui.sourceRag?.ready;
      if(!official&&!legacy){searchResults.textContent='法规库未就绪，可手动填写依据。';return;}
      const response=await fetch((official?'/api/law-corpus/search':'/api/law-rag/search')+'?q='+encodeURIComponent(q)+'&limit=6',{headers:authHeaders(),cache:'no-store'});
      if(!live())return;
      if(response.status===401){requireLogin('访问口令已失效，请登录后重新检索。');throw Error('需要重新登录');}
      if(!response.ok)throw Error('HTTP '+response.status);
      const result=await response.json();if(!live())return;
      const rows=official?result.clauses:result.references;searchResults.replaceChildren();
      if(!Array.isArray(rows)||!rows.length){searchResults.textContent='没有匹配条文；不能据此认定无法规适用。';return;}
      rows.forEach(c=>{const row=elt('div','review-law-candidate');row.append(elt('b','',(c.title||'法规')+' '+(c.clause||'')),elt('small','',String(c.text||c.source_excerpt||'').slice(0,1000)),reviewButton('插入候选引用',()=>addCitation(c,official?'official_candidate':'historical_reference')));searchResults.append(row)});
    }catch(e){if(live())searchResults.textContent='检索失败：'+String(e.message||e)}
    finally{search.disabled=false}
  });
  searchRow.append(query,search);legal.append(searchRow,searchResults);renderCitations();
  const rectify=labeledControl(legal,'整改建议',reviewTextarea(draft.rectification,'填写整改措施及后续核查要求……',3));
  rectify.addEventListener('input',()=>commit({rectification:rectify.value}));
  const deadline=labeledControl(legal,'建议整改期限（可选）',reviewInput(draft.deadline,'','date'));deadline.addEventListener('change',()=>commit({deadline:deadline.value}));
  legal.append(elt('small','','风险等级为人工自定义判断，不自动对应法定隐患分类。法规候选须人工核验。'));
  const measured=reviewDetails(field,'现场测量数据');
  const measurementList=elt('div','review-measurements');measured.append(measurementList);
  function renderMeasurements(){
    measurementList.replaceChildren();
    draft.measurements.forEach((m,index)=>{
      const row=elt('div','review-measurement-row');
      for(const [key,label] of [['name','测量项目'],['value','实测值'],['unit','单位'],['conditions','条件 / 仪器 / 位置']]){
        const input=labeledControl(row,label,reviewInput(m[key],label));
        input.addEventListener('input',()=>{commit({measurements:draft.measurements.map((x,i)=>i===index?{...x,[key]:input.value}:x)});timeUpdate()});
      }
      row.append(reviewButton('删除本行',()=>{commit({measurements:draft.measurements.filter((_,i)=>i!==index)});renderMeasurements();timeUpdate()}));measurementList.append(row);
    });
  }
  measured.append(reviewButton('＋ 添加测量记录',()=>{if(draft.measurements.length>=20){window.alert('每项最多 20 条测量记录');return;}commit({measurements:[...draft.measurements,{name:'',value:'',unit:'',conditions:''}]});renderMeasurements();timeUpdate()}));renderMeasurements();
  const evidence=reviewDetails(field,'补充证据与原始文件');
  evidence.append(elt('small','','原件不压缩、不转换；每份记录 SHA-256。单文件 ≤20 MB，当前批次合计 ≤96 MB / 24 件；JSON 只含附件目录，原件随完整 ZIP 导出。'));
  const fileControls=elt('div','review-inline-actions'),fileList=elt('div','review-file-list'),fileStatus=elt('div','review-file-status');
  fileStatus.setAttribute('role','status');
  function renderFiles(){
    fileList.replaceChildren();
    draft.attachments.forEach(x=>{
      const row=elt('div','review-file-row'),info=elt('div','review-file-info');
      info.append(elt('b','',x.original_name),elt('small','',Math.ceil(x.bytes/1024)+' KB · '+x.added_at+' · SHA-256 '+x.sha256));
      row.append(info);
      if(x.file instanceof Blob){
        if(x.kind==='photo'&&/^image\/(?:png|jpeg|webp|gif|bmp)$/.test(x.mime_type)){
          const img=elt('img','review-file-thumb');const url=URL.createObjectURL(x.file);
          img.alt=x.original_name;img.onload=img.onerror=()=>URL.revokeObjectURL(url);img.src=url;row.prepend(img);
        }
        if(x.kind==='photo'||x.mime_type==='application/pdf')row.append(reviewButton('预览',()=>{
          if(!/^image\/(?:png|jpeg|webp|gif|bmp)$/.test(x.mime_type)&&x.mime_type!=='application/pdf'){fileStatus.textContent='此格式不支持安全内嵌预览，请下载原件。';return;}
          const url=URL.createObjectURL(x.file);window.open(url,'_blank','noopener,noreferrer');setTimeout(()=>URL.revokeObjectURL(url),60000);
        }));
        row.append(reviewButton('下载原件',()=>fileDownload(x.file,x.original_name)));
      }else info.append(elt('small','','原件缺失，请补充文件'));
      row.append(reviewButton('移除',()=>{if(window.confirm('移除此附件与当前检查项的关联？')){commit({attachments:draft.attachments.filter(a=>a.id!==x.id)});renderFiles();timeUpdate()}}));fileList.append(row);
    });
  }
  let adding=false;
  function attachmentPicker(caption,kind,accept){
    const input=elt('input','hidden');input.type='file';input.multiple=true;if(accept)input.accept=accept;
    const button=reviewButton(caption,()=>{if(!adding)input.click()});
    input.addEventListener('change',async()=>{
      const selected=[...input.files];input.value='';if(!selected.length||adding)return;adding=true;reviewAttachmentPending++;fileStatus.textContent='正在计算原件哈希……';
      try{
        const accepted=[];
        for(const file of selected){
          if(!live())return;
          if(!file.size||file.size>EVIDENCE_MAX_FILE)throw Error('文件为空或超过 20 MB：'+file.name);
          if(kind==='photo'&&!/^image\//.test(file.type))throw Error('请选择图片文件：'+file.name);
          const usage=attachmentUsage(data);
          if(usage.count+accepted.length+1>EVIDENCE_MAX_COUNT||usage.bytes+accepted.reduce((n,a)=>n+a.bytes,0)+file.size>EVIDENCE_MAX_BYTES)throw Error('当前批次附件数量或容量达到上限');
          const hash=await digestBlob(file);if(!live())return;
          accepted.push({id:crypto.randomUUID(),original_name:file.name,mime_type:file.type,bytes:file.size,sha256:hash,added_at:new Date().toISOString(),last_modified:file.lastModified,kind,file});
        }
        // Other editors may have added files while hashing; validate again.
        const usage=attachmentUsage(data);
        if(usage.count+accepted.length>EVIDENCE_MAX_COUNT||usage.bytes+accepted.reduce((n,a)=>n+a.bytes,0)>EVIDENCE_MAX_BYTES)throw Error('当前批次附件已达到上限');
        if(commit({attachments:[...draft.attachments,...accepted]})){renderFiles();timeUpdate();fileStatus.textContent='已加入 '+accepted.length+' 个原始文件，等待保存。';if(ui.mode==='upload')void window.EHSOffline?.saveNow();}
      }catch(e){if(live())fileStatus.textContent='添加失败：'+String(e.message||e)}finally{adding=false;reviewAttachmentPending--}
    });fileControls.append(input,button);
  }
  attachmentPicker('＋ 补充现场照片','photo','image/*');
  attachmentPicker('＋ 检测数据 / 文档','document','');
  evidence.append(fileControls,fileStatus,fileList);renderFiles();
  const annotate=reviewDetails(field,'原图标注（独立标注层）');
  appendReviewAnnotation(annotate,draft.annotations,()=>live(),marks=>{if(commit({annotations:marks}))timeUpdate()});
  field.addEventListener('focusout',e=>{if(live()&&ui.mode==='upload'&&!field.contains(e.relatedTarget))void window.EHSOffline?.saveNow()});
  card.append(field);
}

// Independent, normalized-coordinate annotation layer. No writes to original files.
function drawReviewMarks(ctx,marks,w,h){
  const scale=Math.max(1,Math.min(w,h)/420),point=p=>[p.x*w,p.y*h];
  ctx.save();ctx.lineWidth=2.4*scale;ctx.lineCap='round';ctx.lineJoin='round';
  for(const mark of marks){
    const [ax,ay]=point(mark.a),[bx,by]=point(mark.b);
    ctx.strokeStyle=ctx.fillStyle=mark.color;ctx.beginPath();
    if(mark.type==='rect')ctx.strokeRect(ax,ay,bx-ax,by-ay);
    else if(mark.type==='ellipse'){
      ctx.ellipse((ax+bx)/2,(ay+by)/2,Math.max(1,Math.abs(bx-ax)/2),Math.max(1,Math.abs(by-ay)/2),0,0,Math.PI*2);ctx.stroke();
    }else if(mark.type==='arrow'){
      const angle=Math.atan2(by-ay,bx-ax),len=12*scale;
      ctx.moveTo(ax,ay);ctx.lineTo(bx,by);
      ctx.moveTo(bx,by);ctx.lineTo(bx-len*Math.cos(angle-Math.PI/6),by-len*Math.sin(angle-Math.PI/6));
      ctx.moveTo(bx,by);ctx.lineTo(bx-len*Math.cos(angle+Math.PI/6),by-len*Math.sin(angle+Math.PI/6));ctx.stroke();
    }else if(mark.type==='pen'){
      const ps=mark.points||[];if(ps.length){ctx.moveTo(...point(ps[0]));for(const p of ps.slice(1))ctx.lineTo(...point(p));ctx.stroke();}
    }else if(mark.type==='text'){
      ctx.font='bold '+Math.round(16*scale)+'px "Microsoft YaHei", sans-serif';ctx.textBaseline='top';
      ctx.lineWidth=3.5*scale;ctx.strokeStyle=mark.color==='#ffffff'?'#1e2723':'#ffffff';
      ctx.strokeText(mark.text,ax,ay,Math.max(1,w-ax));ctx.fillText(mark.text,ax,ay,Math.max(1,w-ax));ctx.lineWidth=2.4*scale;
    }
  }
  ctx.restore();
}
function reviewImage(src){
  return new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=()=>reject(Error('无法解码照片'));img.src=src;});
}
async function annotatedReviewBlob(file,marks){
  const src=URL.createObjectURL(file);
  try{
    const img=await reviewImage(src);
    const scale=Math.min(1,2200/Math.max(img.naturalWidth,img.naturalHeight));
    const canvas=elt('canvas');canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
    const ctx=canvas.getContext('2d');ctx.drawImage(img,0,0,canvas.width,canvas.height);
    drawReviewMarks(ctx,normalizeMarks(marks),canvas.width,canvas.height);
    return await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error('标注图生成失败')),'image/png'));
  }finally{URL.revokeObjectURL(src);}
}
function appendReviewAnnotation(host,initial,live,onChange){
  let marks=normalizeMarks(initial),undo=[],redo=[],tool='rect',img=null,active=null,loading=false;
  const tools=elt('div','review-annotation-tools'),message=elt('div','review-file-status');
  const stage=elt('div','review-canvas-stage'),canvas=elt('canvas','review-canvas');canvas.width=1;canvas.height=1;canvas.setAttribute('aria-label','人工照片标注画布');stage.append(canvas);
  const color=reviewSelect(Object.fromEntries(MARK_COLORS.map((c,i)=>[c,['红','橙','绿','蓝','白','黑'][i]])),MARK_COLORS[0]);color.setAttribute('aria-label','标注颜色');
  const annotationText=reviewInput('','输入文字标注');annotationText.maxLength=120;annotationText.classList.add('hidden');annotationText.setAttribute('aria-label','标注文字');
  const buttons=[];
  for(const [kind,label] of [['rect','矩形'],['ellipse','圆圈'],['arrow','箭头'],['pen','画笔'],['text','文字'],['erase','橡皮擦']]){
    const button=reviewButton(label,()=>{tool=kind;buttons.forEach(x=>x.button.setAttribute('aria-pressed',String(x.kind===kind)));annotationText.classList.toggle('hidden',kind!=='text');if(kind==='text')annotationText.focus()});
    button.setAttribute('aria-pressed',String(tool===kind));buttons.push({kind,button});tools.append(button);
  }
  function draw(){
    if(!img)return;const ctx=canvas.getContext('2d');ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(img,0,0,canvas.width,canvas.height);
    drawReviewMarks(ctx,active?[...marks,active]:marks,canvas.width,canvas.height);
    message.textContent=marks.length+' 处标注 · 原件不变';
  }
  function change(next,clearRedo=true){
    if(!live())return;
    if(clearRedo){undo.push(marks);if(undo.length>80)undo.shift();redo=[];}marks=normalizeMarks(next);onChange(marks);draw();
  }
  tools.append(color,reviewButton('撤销',()=>{if(undo.length){redo.push(marks);change(undo.pop(),false)}}),
    reviewButton('重做',()=>{if(redo.length){undo.push(marks);change(redo.pop(),false)}}),
    reviewButton('清空标注',()=>{if(marks.length&&window.confirm('清空本检查项标注图层？原图不会被删除。')){change([])}}));
  const download=reviewButton('导出标注图',()=>{
    if(!img||!live())return;canvas.toBlob(blob=>{if(blob)fileDownload(blob,'EHS_'+host.closest('.guided-review-field').dataset.checkId+'_marked.png');else message.textContent='生成标注图失败'},'image/png');
  });tools.append(download);
  host.append(elt('small','','标注仅对应本次分析主图及当前检查项，独立保存；完整 ZIP 同时包含原图、标注图层 JSON 和派生 PNG。'),tools,annotationText,stage,message);
  async function load(){
    if(img||loading||!live())return;loading=true;message.textContent='加载主图……';
    try{
      const loaded=await reviewImage($('previewImage').src);if(!live())return;img=loaded;
      const scale=Math.min(1,1200/Math.max(img.naturalWidth,img.naturalHeight));
      canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));draw();
    }catch(e){message.textContent='主图加载失败：'+String(e.message||e)}finally{loading=false}
  }
  host.parentElement.addEventListener('toggle',()=>{if(host.parentElement.open)void load()});
  function point(e){const r=canvas.getBoundingClientRect();return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/Math.max(1,r.width))),y:Math.max(0,Math.min(1,(e.clientY-r.top)/Math.max(1,r.height)))};}
  const hit=(m,p)=>{
    const pts=m.type==='pen'?(m.points||[]):[m.a,m.b];
    if(!pts.length)return false;
    const xs=pts.map(q=>q.x),ys=pts.map(q=>q.y),pad=.035;
    return p.x>=Math.min(...xs)-pad&&p.x<=Math.max(...xs)+(m.type==='text'?.20:pad)&&p.y>=Math.min(...ys)-pad&&p.y<=Math.max(...ys)+(m.type==='text'?.075:pad);
  };
  canvas.addEventListener('pointerdown',e=>{
    if(!img||!live()||e.button!==0)return;e.preventDefault();const p=point(e);
    if(tool==='erase'){const i=marks.findLastIndex(m=>hit(m,p));if(i>=0){change(marks.filter((_,j)=>j!==i))}return;}
    if(marks.length>=60){message.textContent='每项最多 60 处标注，请先移除旧标注。';return;}
    if(tool==='text'){if(!annotationText.value.trim()){annotationText.focus();message.textContent='请先填写标注文字。';return;}change([...marks,{type:'text',a:p,b:p,color:color.value,text:annotationText.value}]);return;}
    active={type:tool,a:p,b:p,color:color.value};if(tool==='pen')active.points=[p];
    canvas.setPointerCapture(e.pointerId);draw();
  });
  canvas.addEventListener('pointermove',e=>{
    if(!active||!live())return;const p=point(e);active.b=p;if(active.type==='pen'&&active.points.length<600)active.points.push(p);draw();
  });
  canvas.addEventListener('pointerup',e=>{if(!active)return;const next=active;active=null;change([...marks,next]);if(canvas.hasPointerCapture(e.pointerId))canvas.releasePointerCapture(e.pointerId)});
  canvas.addEventListener('pointercancel',()=>{active=null;draw()});
}
function safeArchivePart(value,max=90){
  return String(value||'file').replace(/[\\/:*?"<>|\x00-\x1f]/g,'_').replace(/^\.+/,'_').slice(0,max)||'file';
}
// The manifest has metadata only. Raw evidence and annotation derivatives
// are separate entries; verify each original's SHA-256 before exporting.
async function appendReviewEvidenceToZip(entries,result,original,prefix,manifestDraft){
  if(!result)return;
  const originals=guidedReviewEntries(result,true);
  for(const draft of originals){
    const out=manifestDraft.guided_item_reviews.find(x=>x.check_id===draft.check_id);
    const tag=prefix+'_'+safeArchivePart(draft.check_id,40);
    for(const attachment of draft.attachments){
      if(!(attachment.file instanceof Blob))throw Error('缺少附件原件：'+attachment.original_name);
      if(attachment.file.size!==attachment.bytes||await digestBlob(attachment.file)!==attachment.sha256)throw Error('附件原件校验失败：'+attachment.original_name);
      const name=tag+'_'+attachment.id+'_'+safeArchivePart(attachment.original_name,65);
      entries.push({name,data:attachment.file});
      const meta=out.attachments.find(a=>a.id===attachment.id);meta.archive_name=name;
    }
    if(draft.annotations.length){
      const layer=tag+'_annotations.json',image=tag+'_annotated.png';
      entries.push({name:layer,data:JSON.stringify({coordinate_space:'normalized_original_image',original_unchanged:true,check_id:draft.check_id,shapes:draft.annotations},null,2)});
      entries.push({name:image,data:await annotatedReviewBlob(original,draft.annotations)});
      out.annotation_layer_file=layer;out.annotated_image_file=image;
    }
  }
}
async function downloadCurrentReviewZip(){
  if(ui.busy||!ui.result)return;
  const result=ui.result,snapshot=structuredClone(result),notes=$('reviewNotes').value,revision=reviewRevision(result,notes);
  const button=$('downloadReviewZipBtn');button.disabled=true;
  const sourceFile=ui.mode==='upload'?ui.file:null,sampleId=ui.sampleId;
  const status=$('reviewZipStatus');status.textContent='正在整理原图、附件及标注层……';
  try{
    let original=sourceFile,filename=sourceFile?.name;
    if(!original){const r=await fetch('/samples/'+sampleId,{cache:'force-cache'});if(!r.ok)throw Error('示例原图读取失败');original=await r.blob();filename=sampleId+'.jpg';}
    const originalName='photo_01_'+safeArchivePart(filename);
    const entries=[{name:originalName,data:original}];
    const draft=makeReviewerDraft(snapshot,notes);
    await appendReviewEvidenceToZip(entries,snapshot,original,'photo_01',draft);
    const manifest={product:'EHS Inspector Agent',schema_version:1,human_review_required:true,source:sourceFile?'user_uploaded_local_evidence':'built_in_sample',original_photo:{archive_name:originalName,original_name:filename,bytes:original.size,sha256:await digestBlob(original)},review_draft:{...snapshot,reviewer_draft:draft}};
    entries.unshift({name:'inspection_manifest.json',data:JSON.stringify(manifest,null,2)});
    const zip=await window.EHSOfflineZip.create(entries);
    status.textContent='请核对证据归档预览。';
    const accepted=await EHSExportPreview.download({file:zip,name:'EHS_人工复核与证据.zip',kind:'zip',entries,manifestText:entries[0].data});
    if(accepted){markReviewProtected(result,revision,'exported');status.textContent='已生成完整复核 ZIP（含附件原件、原图及标注）';}
    else status.textContent='已取消导出，可继续修改复核记录。';
  }catch(e){status.textContent='ZIP 导出失败：'+String(e.message||e)}finally{button.disabled=false}
}

function showResults(data){
  setWorkspacePhase('active');
  renderRagResults(data);
  show('runningState',false);show('errorState',false);show('idleState',false);show('completeState',true);
  setBadge(data.status==='CANDIDATES_READY'?'候选已生成':'部分检查未完成',data.status==='CANDIDATES_READY'?'done':'failure');
  const open=data.open_candidates||[];const guided=data.guided_results||[];
  text('metricOpen',open.length);text('metricGuided',guided.filter(x=>x.status==='abnormal_visible').length);
  text('metricChecks',(data.checks||[]).length);
  const failures=data.failed_check_errors||[];
  const pendingChecks=(data.failed_check_ids||[]).length;
  show('partialDiagnostic',pendingChecks>0);
  if(pendingChecks)text('partialDiagnostic','有 '+pendingChecks+' 项检查未完成；错误类别：'+[...new Set(failures.map(x=>x.error_code))].join('、')+'。这不代表现场无异常。');
  renderTags('sceneTags',data.scene_tags,tag=>sceneNames[tag]||tag);
  text('sceneObjects',data.visible_objects?.length?'可见对象：'+data.visible_objects.join('、'):'未识别到明确的设备或对象。');
  const equipmentReview=data.equipment_catalog_screening||{};
  const equipmentHits=Array.isArray(equipmentReview.matches)?equipmentReview.matches:[];
  const equipmentIncomplete=['SCREENING_UNAVAILABLE','PARTIAL_SCREENING_NEEDS_REVIEW'].includes(equipmentReview.screening_status);
  show('equipmentCatalogSection',equipmentHits.length>0||equipmentIncomplete);
  const catalogHost=$('equipmentCatalogMatches');catalogHost.replaceChildren();
  if(equipmentIncomplete)catalogHost.append(elt('div','empty','设备目录筛查未完整完成，视觉检查结果仍保留；请人工核验目录。'));
  equipmentHits.forEach(hit=>{
    const card=elt('div','check-card');
    card.append(elt('h4','',(hit.catalog_name||'未知工艺/设备')+' · '+(hit.catalog_type||'目录待核')));
    appendLine(card,'目录限制范围',hit.scope_and_exceptions);
    appendLine(card,'核验状态','模型仅识别到可能相关名称；还需铭牌、工艺、接触物料及公告生效范围复核');
    if(hit.source_url&&/^https:\/\//.test(hit.source_url)){
      const a=elt('a','','查看官方淘汰/限制目录');
      a.href=hit.source_url;a.target='_blank';a.rel='noopener noreferrer';
      card.append(a);
    }
    catalogHost.append(card);
  });
  const findings=$('openFindings');findings.replaceChildren();
  if(!open.length)findings.append(elt('div','empty','开放通道没有提出风险候选。这不等于现场安全。'));
  open.forEach((o,i)=>{const c=elt('div','finding-card');c.append(elt('h4','',String(i+1).padStart(2,'0')+' · '+(o.risk_candidate||'待核实风险')));
    appendLine(c,'可见事实',o.visible_fact);appendLine(c,'不能确认',o.uncertainty);
    appendLine(c,'现场建议核实',(o.on_site_checks||[]).join('；'));findings.append(c);
  });
  const checkList=$('guidedFindings');checkList.replaceChildren();
  const resultById=new Map(guided.map(x=>[x.check_id,x]));
  // Presentation only. Every check remains visible or explicitly expandable.
  const groups=[
    {status:'abnormal_visible',title:'可见异常线索',items:[]},
    {status:'insufficient_evidence',title:'证据不足',items:[]},
    {status:'model_unanswered',title:'检查未完成',items:[]},
    {status:'no_abnormality_visible',title:'所拍范围未见异常',items:[]},
    {status:'not_in_frame',title:'不在画面内',items:[]},
    {status:'not_applicable',title:'不涉及',items:[]}
  ];
  const byStatus=new Map(groups.map(g=>[g.status,g]));
  const checks=Array.isArray(data.checks)?data.checks:[];
  checks.forEach(c=>{
    const item=resultById.get(c.id);
    const status=item&&byStatus.has(item.status)?item.status:'model_unanswered';
    byStatus.get(status).items.push({c,item,status});
  });
  const folded=byStatus.get('not_in_frame').items.length+byStatus.get('not_applicable').items.length;
  text('guidedDisplaySummary','本次复查 '+checks.length+' 项；'+
    groups.filter(g=>g.items.length).map(g=>g.title+' '+g.items.length+' 项').join('，')+
    (checks.length?'。':'')+(folded?'不在画面内及不涉及的项目默认折叠，点击标题展开。':'')+
    ' 未见异常仅限所拍范围，不代表现场安全。');
  if(!checks.length)checkList.append(elt('div','empty','本次未返回专业检查项，不代表现场安全。'));
  groups.forEach(group=>{
    if(!group.items.length)return;
    const collapsed=['not_in_frame','not_applicable'].includes(group.status);
    const section=elt(collapsed?'details':'section','guided-evidence-group');
    section.dataset.evidenceStatus=group.status;
    if(collapsed)section.classList.add('guided-collapsible');
    const groupHead=elt(collapsed?'summary':'div','guided-evidence-heading');
    groupHead.append(elt('h4','',group.title),elt('span','guided-evidence-count',group.items.length+' 项'));
    if(collapsed){
      groupHead.append(elt('span','guided-expand-label','点击展开'),elt('span','guided-collapse-label','点击收起'),elt('span','guided-group-chevron','⌄'));
    }
    section.append(groupHead);
    const groupBody=collapsed?elt('div','guided-evidence-body'):section;
    if(collapsed)section.append(groupBody);
    group.items.forEach(({c,item,status})=>{
    const missing=status==='model_unanswered';
    const card=elt('div','check-card');const head=elt('div','check-title');
    head.append(elt('h4','',c.id+' · '+(checkNames[c.id]||c.question)));
    head.append(elt('span','status-flag '+(status==='abnormal_visible'?'abnormal':missing?'unanswered':''),status==='not_applicable'?'不涉及':statusNames[status]||status));card.append(head);
    if(missing)card.append(elt('p','','模型未完成或未返回明确检查状态；不作为“未见异常”。'));
    else{appendLine(card,'可见事实',item.visible_fact);appendLine(card,'可能风险',item.risk_candidate);
      appendLine(card,'局限',item.uncertainty);appendLine(card,'建议核实',(item.on_site_checks||[]).join('；'));
      if(Array.isArray(item.local_hard_rule_flags)&&item.local_hard_rule_flags.length){
        const names={'EHS-HR-01':'提前采用新版标准的日期与适用性',
                     'EHS-HR-02':'防火间距分类核验、禁止统一10米或任意减距'};
        appendLine(card,'本地硬规则',item.local_hard_rule_flags.map(x=>names[x]||x).join('；')+
          '（已纠正无依据的断言，待现场专业核实）');
      }
      if(item.model_legal_text_filtered){
        appendLine(card,'引用防错','模型输出过未经核验的法规或违法结论，相关文字已屏蔽。');
      }
      if(data.official_law_articles?.enabled &&
         ['abnormal_visible','insufficient_evidence'].includes(item.status)){
        const cites=Array.isArray(item.rag_citations)?item.rag_citations:[];
        if(cites.length){
          appendLine(card,'RAG引用','下列条文为研究候选，未经人工适用性核验');
          cites.forEach(source=>{
            const p=elt('p','rag-evidence-item','');
            const url=source.official_url;
            const label=(source.title||'法规')+' · '+(source.clause||'');
            if(url&&/^https:\/\//.test(url)){
              const a=elt('a','',label);a.href=url;a.target='_blank';a.rel='noopener noreferrer';
              p.append(a);
            }else p.textContent=label;
            p.append(document.createTextNode('  [编号 '+(source.source_id||'')+']'));
            card.append(p);
          });
        }else appendLine(card,'RAG引用','本检查项暂无可确认关联的条文引用；不代表没有适用法规。');
      }
    }
      if(!missing&&['abnormal_visible','insufficient_evidence','no_abnormality_visible'].includes(status)){
        appendGuidedReview(card,data,c.id);
      }
      groupBody.append(card);
    });
    checkList.append(section);
  });
  updateReviewSummary(data);refreshReviewSaveIndicators();text('reviewZipStatus','');
}
async function download(){if(!ui.result)return;const notes=$('reviewNotes').value;
 const documentData={...ui.result,reviewer_draft:makeReviewerDraft(ui.result,notes)};
 const blob=new Blob([JSON.stringify(documentData,null,2)],{type:'application/json;charset=utf-8'});
 const result=ui.result,revision=JSON.stringify(documentData.reviewer_draft),hasAttachments=hasReviewAttachments(result);
 const button=$('downloadBtn');button.disabled=true;
 try{
   const accepted=await EHSExportPreview.download({file:blob,name:'EHS_Agent_人工审核草案.json',kind:'json',
     note:'以下是即将下载的完整 JSON。确认后导出，返回修改不视为已导出。'+(hasAttachments?' 附件原件需另行导出完整 ZIP。':'')});
   if(!accepted){text('reviewZipStatus','已取消导出，可继续修改复核记录。');return;}
   if(!hasAttachments)markReviewProtected(result,revision,'exported');
   text('reviewZipStatus',hasAttachments?'JSON 已生成；附件原件需另行导出完整 ZIP。':'JSON 审核草案已生成。');
 }catch(error){text('reviewZipStatus','JSON 预览或导出失败：'+String(error.message||error));}
 finally{button.disabled=false;}
}
// User-selected inspection export. Snapshots are taken once, and only the
// selected sections are included. A partial download is not a complete backup.
const INSPECTION_EXPORT_SECTIONS=[
  ['photo','现场原图','原图与文件信息'],
  ['scene','场景与设备识别','场景、可见对象及淘汰设备筛查'],
  ['open','开放式检查风险候选','可见事实、可能风险、待核实事项'],
  ['guided','行业法规与专业规则复查','全部检查状态，包括折叠项目'],
  ['law','法规检索与引用','候选条文、历史检索线索及人工依据'],
  ['review','人工复核与总审','逐项意见、等级、整改、测量、总审'],
  ['attachments','补充照片及检测附件','JSON 内嵌原件；Word 嵌入图片并列附件目录'],
  ['annotations','照片标注','Word 标注图；JSON 独立坐标数据']
];
let inspectionDownloadBusy=false;
let lastInspectionDownload=null;
function inspectionDownloadOptions(defaultScope){
  return new Promise(resolve=>{
    const d=elt('dialog','ehs-export-preview inspection-export-options');
    d.setAttribute('aria-labelledby','inspectionExportTitle');
    const head=elt('header','export-preview-header'),heading=elt('div','export-preview-heading');
    const title=elt('h2','','下载检查记录');title.id='inspectionExportTitle';
    heading.append(title,elt('div','export-preview-file-meta','选择内容及格式，下一步预览后再下载'));
    const close=elt('button','export-preview-close','×');close.type='button';close.setAttribute('aria-label','关闭下载设置');head.append(heading,close);
    const body=elt('div','export-preview-scroll inspection-export-body');
    const scopeBox=elt('fieldset','inspection-export-section');scopeBox.append(elt('legend','','下载范围'));
    const formatBox=elt('fieldset','inspection-export-section');formatBox.append(elt('legend','','文件格式'));
    function choice(box,name,value,label,description,checked,type='radio'){
      const wrapper=elt('label','inspection-export-option'),input=elt('input');input.type=type;input.name=name;input.value=value;input.checked=checked;
      const descriptionBox=elt('span','inspection-export-option-text');descriptionBox.append(elt('b','',label),elt('small','',description));wrapper.append(input,descriptionBox);box.append(wrapper);return input;
    }
    const batchAvailable=ui.mode==='upload'&&ui.batchItems.length>1;
    choice(scopeBox,'inspectionExportScope','current','当前照片','当前显示的检查记录',defaultScope!=='batch'||!batchAvailable);
    if(batchAvailable)choice(scopeBox,'inspectionExportScope','batch','整个批次',ui.batchItems.length+' 张照片及对应记录',defaultScope==='batch');
    const formats=lastInspectionDownload?.formats||['word'];
    choice(formatBox,'inspectionExportFormat','word','Word (.docx)','独立可编辑报告，嵌入图片显示副本',formats.includes('word'),'checkbox');
    choice(formatBox,'inspectionExportFormat','json','JSON (.json)','结构化记录，可内嵌所选原始文件（Base64）',formats.includes('json'),'checkbox');
    const formatHint=elt('p','inspection-export-format-hint','');
    formatHint.setAttribute('aria-live','polite');formatBox.append(formatHint);
    const sections=elt('fieldset','inspection-export-section inspection-export-content');sections.append(elt('legend','','下载内容'));
    const controls=elt('div','inspection-export-selection-actions');
    const selectAll=elt('button','review-tool-button','全选'),clearAll=elt('button','review-tool-button','清空');selectAll.type=clearAll.type='button';controls.append(selectAll,clearAll);sections.append(controls);
    const choices=elt('div','inspection-export-choices'),checks=[];
    for(const [key,label,description] of INSPECTION_EXPORT_SECTIONS){
      const wrapper=elt('label','inspection-export-option'),input=elt('input');input.type='checkbox';input.value=key;input.checked=lastInspectionDownload?lastInspectionDownload.sections.includes(key):true;
      const txt=elt('span','inspection-export-option-text');txt.append(elt('b','',label),elt('small','',description));wrapper.append(input,txt);choices.append(wrapper);checks.push(input);
    }
    sections.append(choices);
    const note=elt('p','inspection-export-note');note.setAttribute('role','status');
    body.append(scopeBox,formatBox,sections,note);
    const footer=elt('footer','export-preview-footer'),cancel=elt('button','export-preview-cancel','取消'),next=elt('button','export-preview-confirm','下一步：预览');cancel.type=next.type='button';footer.append(cancel,next);
    d.append(head,body,footer);document.body.append(d);
    const previous=document.activeElement;
    const selected=()=>checks.filter(x=>x.checked).map(x=>x.value);
    const currentFormats=()=>Array.from(d.querySelectorAll('input[name="inspectionExportFormat"]:checked'),x=>x.value);
    function refresh(){
      const f=currentFormats(),s=selected();
      next.disabled=!s.length||!f.length;
      formatHint.textContent=f.length>1?'已选两种格式，将自动打包为一个 ZIP。':f.length===1?'直接下载 '+(f[0]==='word'?'DOCX':'JSON')+'，不再打包 ZIP。':'请选择至少一种文件格式。';
      const remarks=[];
      if(f.includes('word'))remarks.push('Word 嵌入图片显示副本，非图片附件以目录列出。');
      if(f.includes('json'))remarks.push('JSON 将所选原图和补充附件的原始字节以 Base64 内嵌，并保留文件名、类型和 SHA-256；标注保存为坐标数据。');
      note.textContent=remarks.join(' ')+' 已选 '+s.length+'/'+checks.length+' 项。部分导出不等于完整备份；完整证据 ZIP 仍可从本机记录导出。';
    }
    selectAll.addEventListener('click',()=>{checks.forEach(x=>x.checked=true);refresh()});
    clearAll.addEventListener('click',()=>{checks.forEach(x=>x.checked=false);refresh()});
    d.addEventListener('change',refresh);refresh();
    let done=false;
    function finish(value){if(done)return;done=true;if(d.open)d.close();d.remove();if(previous?.isConnected)previous.focus({preventScroll:true});resolve(value)}
    close.addEventListener('click',()=>finish(null));cancel.addEventListener('click',()=>finish(null));
    d.addEventListener('cancel',e=>{e.preventDefault();finish(null)});d.addEventListener('close',()=>finish(null));
    next.addEventListener('click',()=>{if(!selected().length||!currentFormats().length)return;const value={scope:d.querySelector('input[name="inspectionExportScope"]:checked').value,formats:currentFormats(),sections:selected()};lastInspectionDownload=value;finish(value)});
    try{d.showModal();next.focus();}catch(e){finish(null);}
  });
}
function inspectionExportSnapshot(options){
  if(ui.mode==='upload'){
    const items=options.scope==='batch'?ui.batchItems.map((item,i)=>({item,i})):
      ui.batchItems[ui.activeUpload]?[{item:ui.batchItems[ui.activeUpload],i:ui.activeUpload}]:[];
    return items.map(({item,i})=>{
      const notes=i===ui.activeUpload?$('offlineManualNotes').value:item.notes||'';
      return {file:item.file,name:item.file.name,status:item.status,error:item.error||'',notes,ref:item.result,
        result:item.result?structuredClone(item.result):null,revision:item.result?reviewRevision(item.result,notes):null,index:i+1,previousAttemptId:item.previousAttemptId||null};
    });
  }
  if(!ui.result)return [];
  const notes=$('reviewNotes').value;
  return [{file:null,name:ui.sampleId+'.jpg',sampleId:ui.sampleId,status:'done',error:'',notes,ref:ui.result,
    result:structuredClone(ui.result),revision:reviewRevision(ui.result,notes),index:1}];
}
function selectedInspectionRecord(item,sections){
  const has=key=>sections.includes(key),r=item.result;
  const out={index:item.index,file_name:item.name,status:item.status,error:item.error||null,previous_attempt_id:item.previousAttemptId||null};
  if(!r){
    if(has('review'))out.reviewer_draft={manual_notes:item.notes,status:'UNVERIFIED_USER_DRAFT',needs_professional_confirmation:true};
    return out;
  }
  const fullAI=['scene','open','guided','law'].every(has);
  const data=fullAI?structuredClone(r):{status:r.status||'UNKNOWN'};
  const pick=(obj,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(obj||{},k)).map(k=>[k,structuredClone(obj[k])]));
  const modelFields=['visible_fact','risk_candidate','uncertainty','on_site_checks','model_legal_text_filtered'];
  const openFields=['photo_id',...modelFields];
  const guidedFields=['check_id','photo_ids','status',...modelFields,'local_hard_rule_flags'];
  const openLawFields=['rag_reference_candidates','rag_reference_status'];
  const guidedLawFields=['rag_citations','rag_citation_status','rag_available_source_ids'];
  delete data.reviewer_draft;
  if(!fullAI){
    if(has('scene'))for(const key of ['scene_tags','visible_objects','equipment_catalog_screening'])if(Object.hasOwn(r,key))data[key]=structuredClone(r[key]);
    if(has('open')){
      data.open_candidates=(r.open_candidates||[]).map(x=>pick(x,has('law')?[...openFields,...openLawFields]:openFields));
    }
    if(has('guided')){
      data.checks=(r.checks||[]).map(x=>pick(x,['id','question']));
      data.guided_results=(r.guided_results||[]).map(x=>pick(x,has('law')?[...guidedFields,...guidedLawFields]:guidedFields));
      data.failed_check_ids=structuredClone(r.failed_check_ids||[]);
      data.failed_check_errors=(r.failed_check_errors||[]).map(x=>pick(x,['check_ids','error_code','upstream_http_status']));
    }
    if(has('law')){
      for(const key of ['law_reference_rag','official_law_articles','open_law_reference_retrieval','law_reference_retrieval_status','law_verification','legal_applicability_review'])if(Object.hasOwn(r,key))data[key]=structuredClone(r[key]);
      if(!has('guided'))data.check_reference_candidates=(r.guided_results||[]).filter(x=>Array.isArray(x.rag_citations)&&x.rag_citations.length).map(x=>({check_id:x.check_id,rag_citations:structuredClone(x.rag_citations)}));
      if(!has('open'))data.open_reference_candidates=(r.open_candidates||[]).flatMap((x,i)=>Array.isArray(x.rag_reference_candidates)&&x.rag_reference_candidates.length?[{index:i+1,rag_reference_candidates:structuredClone(x.rag_reference_candidates)}]:[]);
    }
  }
  if(['review','law','attachments','annotations'].some(has)){
    const draft=makeReviewerDraft(r,item.notes);
    const filtered={status:'UNVERIFIED_USER_DRAFT',needs_professional_confirmation:true};
    if(has('review')){filtered.manual_notes=draft.manual_notes;filtered.review_statistics=draft.review_statistics;}
    filtered.guided_item_reviews=draft.guided_item_reviews.map(x=>{
      const entry={check_id:x.check_id};
      if(has('review'))for(const key of ['decision','manual_notes','rich_html','risk_level','rectification','deadline','reviewer','updated_at','measurements'])entry[key]=x[key];
      if(has('law')){entry.legal_basis=x.legal_basis;entry.citations=x.citations;}
      if(has('attachments'))entry.attachments=x.attachments;
      if(has('annotations'))entry.annotations=x.annotations;
      return entry;
    }).filter(x=>has('review')||x.legal_basis||x.citations?.length||x.attachments?.length||x.annotations?.length);
    data.reviewer_draft=filtered;
  }
  out.review_draft=data;
  return out;
}
async function inspectionOriginal(item){
  if(item.file instanceof Blob)return item.file;
  if(!item.sampleId||!Object.hasOwn(sampleNames,item.sampleId))throw Error('原图不可用：'+item.name);
  const response=await fetch('/samples/'+item.sampleId,{cache:'force-cache'});
  if(!response.ok)throw Error('无法读取示例原图');
  return response.blob();
}
async function reportPhoto(blob,name){
  const url=URL.createObjectURL(blob);
  try{
    const image=await reviewImage(url);
    const scale=Math.min(1,1280/Math.max(image.naturalWidth,image.naturalHeight));
    const canvas=elt('canvas');canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));canvas.height=Math.max(1,Math.round(image.naturalHeight*scale));
    const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(image,0,0,canvas.width,canvas.height);
    const jpeg=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error('Word 图片生成失败')),'image/jpeg',.88));
    return {type:'image',blob:jpeg,width:canvas.width,height:canvas.height,name};
  }finally{URL.revokeObjectURL(url)}
}
function reportRichRuns(review){
  if(!review?.rich_html)return [{text:review?.manual_notes||'未填写'}];
  const t=document.createElement('template');t.innerHTML=sanitizeReviewHTML(review.rich_html);
  const result=[];
  function walk(n,format,depth){
    if(depth>40)return;
    if(n.nodeType===Node.TEXT_NODE){result.push({...format,text:n.textContent});return;}
    if(n.nodeType!==Node.ELEMENT_NODE)return;
    const tag=n.tagName,styles=allowedReviewStyles(n),next={...format};
    if(['B','STRONG'].includes(tag)||styles.fontWeight==='bold')next.bold=true;
    if(['I','EM'].includes(tag)||styles.fontStyle==='italic')next.italic=true;
    if(tag==='U'||styles.textDecorationLine?.includes('underline'))next.underline=true;
    if(['S','STRIKE'].includes(tag)||styles.textDecorationLine?.includes('line-through'))next.strike=true;
    if(styles.color)next.color=styles.color;
    if(styles.backgroundColor)next.background=styles.backgroundColor;
    if(tag==='BR'){result.push({text:'\n'});return;}
    if(tag==='LI'){
      const parent=n.parentElement;
      result.push({text:parent?.tagName==='OL'?(Array.from(parent.children).indexOf(n)+1)+'. ':'• '});
    }
    for(const child of n.childNodes)walk(child,next,depth+1);
    if(['DIV','P','LI'].includes(tag))result.push({text:'\n'});
  }
  for(const n of t.content.childNodes)walk(n,{},0);
  return result.some(x=>x.text.trim())?result:[{text:review.manual_notes||'未填写'}];
}
async function makeInspectionReport(manifest,items,options,originals){
  const blocks=[],has=key=>options.sections.includes(key);
  const p=(text,style='Normal',center=false)=>blocks.push({text:String(text??''),style,center});
  const h=(text,level=1)=>p(text,level===1?'Heading1':'Heading2');
  const kv=(label,value)=>{if(value!==undefined&&value!==null&&String(value).trim())blocks.push({runs:[{text:label+'：',bold:true},{text:String(value)}]});};
  const arr=x=>Array.isArray(x)?x:[];
  const values=x=>arr(x).map(v=>String(v)).join('；');
  const no='暂无记录；不代表现场无异常或符合法规。';
  const labelStatus=s=>s==='not_applicable'?'不涉及':statusNames[s]||s||'检查未完成';
  function citations(refs){
    arr(refs).forEach(c=>{
      p((c.title||'法规候选')+' '+(c.clause||''),'Heading2');kv('来源编号',c.source_id);kv('原文或引用',c.text||c.source_excerpt);kv('来源',c.official_url||c.source_url);
      if(c.source_section||c.source_paragraph)kv('原文位置',[c.source_section,c.source_paragraph].filter(Boolean).join(' · '));
      kv('标准编号',values(c.standard_codes));p('候选依据，须人工核验有效版本及适用性。','Caption');
    });
  }
  p('现场安全检查与人工复核记录','Title',true);
  p('内部检查资料草稿 · 非正式合规结论','Caption',true);
  kv('导出时间',new Date(manifest.exported_at).toLocaleString('zh-CN'));
  kv('记录范围',items.length+' 张照片');
  kv('已选内容',INSPECTION_EXPORT_SECTIONS.filter(x=>has(x[0])).map(x=>x[1]).join('、'));
  p('以下内容区分 AI 风险候选与人工复核意见。缺少证据或所拍范围未见异常，均不能证明现场安全。请由专业人员核实。');
  for(let i=0;i<items.length;i++){
    const item=items[i],rec=manifest.images[i],data=rec.review_draft||{},draft=data.reviewer_draft||rec.reviewer_draft||{},original=originals[i];
    h('照片 '+String(rec.index).padStart(2,'0')+' · '+rec.file_name);
    kv('分析状态',({done:'已完成',pending:'尚未分析',running:'分析未完成',failed:'分析失败',uncertain:'结果未确定'})[rec.status]||rec.status);kv('失败或中断说明',rec.error);
    if(has('photo')){
      h('现场原图',2);kv('原始文件名',rec.file_name);kv('原件 SHA-256',rec.original_photo?.sha256);
      if(original)blocks.push(await reportPhoto(original,rec.file_name));
      p('文档内为显示副本；原件可通过 JSON 内嵌数据或完整证据备份取得。','Caption');
    }
    if(has('scene')){
      h('场景与设备识别',2);kv('场景',arr(data.scene_tags).map(x=>sceneNames[x]||x).join('、'));kv('可见对象',values(data.visible_objects));
      if(!arr(data.scene_tags).length&&!arr(data.visible_objects).length)p(no);
      const hits=arr(data.equipment_catalog_screening?.matches);
      if(['SCREENING_UNAVAILABLE','PARTIAL_SCREENING_NEEDS_REVIEW'].includes(data.equipment_catalog_screening?.screening_status))p('设备目录筛查未完整完成；待人工核验。','Caption');
      if(hits.length){p('淘汰/限制设备目录候选');for(const hit of hits){kv('目录条目',hit.catalog_name);kv('类别',hit.catalog_type);kv('限制及适用范围',hit.scope_and_exceptions);kv('来源',hit.source_url);}}
    }
    if(has('open')){
      h('开放式检查风险候选',2);
      const rows=arr(data.open_candidates);if(!rows.length)p(no);
      rows.forEach((x,j)=>{p((j+1)+'. '+(x.risk_candidate||'待核实风险'),'Heading2');kv('可见事实',x.visible_fact);kv('不能确认',x.uncertainty);kv('现场建议核实',values(x.on_site_checks));if(has('law'))citations(x.rag_reference_candidates);});
    }
    if(has('guided')){
      h('行业法规与专业规则复查',2);
      const byId=new Map(arr(data.guided_results).map(x=>[String(x.check_id),x]));
      const order=['abnormal_visible','insufficient_evidence','model_unanswered','no_abnormality_visible','not_in_frame','not_applicable'];
      const rows=arr(data.checks).map(c=>({c,x:byId.get(String(c.id))})).sort((a,b)=>(order.indexOf(a.x?.status||'model_unanswered')+6)%6-(order.indexOf(b.x?.status||'model_unanswered')+6)%6);
      if(!rows.length)p(no);
      for(const {c,x} of rows){
        p(String(c.id)+' · '+(checkNames[c.id]||c.question||'检查项'),'Heading2');kv('检查状态',labelStatus(x?.status||'model_unanswered'));
        if(!x||x.status==='model_unanswered')p('模型未完成该检查，不作为未见异常。');
        else{kv('可见事实',x.visible_fact);kv('可能风险',x.risk_candidate);kv('局限',x.uncertainty);kv('建议核实',values(x.on_site_checks));kv('本地专业规则线索',values(x.local_hard_rule_flags));if(x.model_legal_text_filtered)p('未经核验的法规或违法断言已过滤。','Caption');if(has('law'))citations(x.rag_citations);}
      }
      if(arr(data.failed_check_ids).length)kv('未完成的检查编号',values(data.failed_check_ids));
    }
    if(has('law')){
      h('法规检索记录与引用参考',2);
      const official=arr(data.official_law_articles?.articles),historical=arr(data.law_reference_rag?.references);
      if(official.length){p('政府来源条文候选');citations(official);}
      if(historical.length){p('历史报告引用线索（未独立核验）');citations(historical);}
      for(const x of arr(data.check_reference_candidates)){kv('关联检查项',x.check_id);citations(x.rag_citations);}
      for(const x of arr(data.open_reference_candidates)){kv('关联开放式风险编号',x.index);citations(x.rag_reference_candidates);}
      if(!official.length&&!historical.length&&!arr(data.check_reference_candidates).length&&!arr(data.open_reference_candidates).length)p('暂无独立检索条目；不能据此认定没有适用法规。');
      for(const x of arr(draft.guided_item_reviews).filter(x=>x.legal_basis||x.citations?.length)){
        p(x.check_id+' · 人工法规及专业判断依据','Heading2');kv('依据',x.legal_basis);citations(x.citations);
      }
    }
    if(has('review')){
      h('逐项人工复核与总审',2);
      const stats=draft.review_statistics;
      if(stats){kv('复核进度',stats.reviewed+' / '+stats.total+' 项；已作判断 '+stats.decided+' 项');kv('状态统计',Object.entries(REVIEW_STATES).map(([key,label])=>label+' '+(stats[key]||0)+' 项').join('；'));}
      for(const x of arr(draft.guided_item_reviews)){
        p(x.check_id+' · 人工复核','Heading2');kv('检查问题',checkNames[x.check_id]||arr(data.checks).find(c=>String(c.id)===String(x.check_id))?.question);
        kv('复核结果',REVIEW_STATES[x.decision]||'尚未复核');kv('人工风险等级',RISK_LEVELS[x.risk_level]||'未评定');kv('复核人员',x.reviewer);kv('编辑时间',x.updated_at);
        if(x.manual_notes||x.rich_html){p('复核意见：');blocks.push({runs:reportRichRuns(x)});}else p('复核意见：未填写');
        kv('整改建议',x.rectification);kv('建议整改期限',x.deadline);
        if(arr(x.measurements).length)blocks.push({type:'table',headers:['测量项目','实测值','单位','条件 / 仪器 / 位置'],rows:x.measurements.map(m=>[m.name,m.value,m.unit,m.conditions])});
      }
      p('人工复核总审意见','Heading2');p(draft.manual_notes||'未填写');
    }
    if(has('attachments')){
      h('补充证据与附件目录',2);
      const originalsById=new Map(guidedReviewEntries(item.result,true).map(x=>[x.check_id,x]));
      let count=0;
      for(const x of arr(draft.guided_item_reviews)){
        for(const a of arr(x.attachments)){
          count++;p(x.check_id+' · '+a.original_name,'Heading2');kv('大小',a.bytes+' B');kv('添加时间',a.added_at);kv('原件 SHA-256',a.sha256);
          const raw=originalsById.get(x.check_id)?.attachments.find(v=>v.id===a.id)?.file;
          if(raw instanceof Blob&&/^image\/(?:png|jpeg|webp|gif|bmp)$/.test(a.mime_type)){
            try{blocks.push(await reportPhoto(raw,a.original_name));}catch{p('图片无法嵌入，请通过 JSON 内嵌数据或完整证据备份查阅原件。','Caption');}
          }
        }
      }
      if(!count)p('未添加补充附件。');
      else p('非图片附件仅列目录；所有附件原件可通过 JSON 内嵌数据或完整证据备份取得。','Caption');
    }
    if(has('annotations')){
      h('人工照片标注',2);let count=0;
      for(const x of arr(draft.guided_item_reviews)){
        if(!arr(x.annotations).length)continue;
        count++;p(x.check_id+' · '+x.annotations.length+' 处标注','Heading2');
        if(original)blocks.push(await reportPhoto(await annotatedReviewBlob(original,x.annotations),x.check_id+' 标注图'));
        p('派生标注图，未修改现场原件。','Caption');
      }
      if(!count)p('未添加照片标注。');
    }
  }
  p('本文件为人工审核草稿，须具备相应专业能力的人员复核确认。','Caption');
  return EHSInspectionDocx.create(blocks);
}
// JSON is a text container, not a document renderer. Encode selected raw
// bytes, retain a verifiable descriptor, and omit only the long Base64 field
// from the on-screen preview (never from the file being downloaded).
const EMBEDDED_JSON_MAX=220*1024*1024;
function blobBase64(blob){
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>{const s=String(reader.result),i=s.indexOf(',');if(i<0)reject(Error('文件编码失败'));else resolve(s.slice(i+1));};
    reader.onerror=()=>reject(Error('无法读取原件：'+String(reader.error?.message||'')));
    reader.onabort=()=>reject(Error('原件读取已取消'));
    reader.readAsDataURL(blob);
  });
}
async function makeEmbeddedInspectionJSON(manifest,files){
  const base={...manifest,format:'json',embedded_file_encoding:'base64',embedded_files_count:files.length};
  const text=JSON.stringify(base,null,2),encoder=new TextEncoder();
  const metadata=files.map(x=>({...x.meta,encoding:'base64'}));
  const estimate=encoder.encode(text).byteLength+metadata.reduce((n,m)=>n+encoder.encode(JSON.stringify(m)).byteLength+4*Math.ceil(m.bytes/3)+100,0);
  if(estimate>EMBEDDED_JSON_MAX)throw Error('JSON 内嵌文件后超过 220 MB，请减少下载内容或分批下载。');
  const parts=[text.slice(0,-1),',\n  "embedded_files": ['];
  for(let i=0;i<files.length;i++){
    const file=files[i],meta=metadata[i];
    if(!(file.blob instanceof Blob)||file.blob.size!==meta.bytes)throw Error('原件长度校验失败：'+meta.original_name);
    const b64=await blobBase64(file.blob);
    if(b64.length!==4*Math.ceil(meta.bytes/3))throw Error('原件 Base64 长度校验失败：'+meta.original_name);
    parts.push(i?',\n':'\n',JSON.stringify(meta).slice(0,-1),',"data_base64":"',b64,'"}');
  }
  parts.push('\n  ]\n}');
  const file=new Blob(parts,{type:'application/json;charset=utf-8'});
  if(file.size>EMBEDDED_JSON_MAX)throw Error('JSON 文件超过 220 MB，请分批下载。');
  // Preserve exact visible structured fields, names, sizes and hashes.
  // The downloadable bytes are the unmodified JSON above.
  const previewText=files.length?JSON.stringify({...base,embedded_files:metadata.map(m=>({...m,data_base64:'[预览省略 '+4*Math.ceil(m.bytes/3)+' 个 Base64 字符；下载文件包含完整原始字节]'}))},null,2):JSON.stringify({...base,embedded_files:[]},null,2);
  return {file,previewText,embeddedCount:files.length};
}
async function openInspectionDownload(defaultScope='current'){
  if(ui.busy||inspectionDownloadBusy||reviewAttachmentPending>0)return;
  if(!ui.result&&!ui.batchItems.some(x=>x.result))return;
  inspectionDownloadBusy=true;
  const status=$('reviewZipStatus');
  try{
    const options=await inspectionDownloadOptions(defaultScope);if(!options)return;
    const items=inspectionExportSnapshot(options);if(!items.length)throw Error('没有可导出的照片或记录');
    const localProtection=ui.mode==='upload'&&(options.scope==='batch'||ui.batchItems.length===1)?window.EHSOffline?.exportProtection():null;
    const has=key=>options.sections.includes(key),word=options.formats.includes('word'),json=options.formats.includes('json');
    const manifest={product:'EHS Inspector Agent',schema_version:3,purpose:'human_review_drafts',exported_at:new Date().toISOString(),scope:options.scope,selected_sections:options.sections,export_formats:options.formats,human_review_required:true,images:items.map(item=>selectedInspectionRecord(item,options.sections))};
    status.textContent='正在生成所选内容的预览……';
    const embedded=[],originals=[];
    for(let i=0;i<items.length;i++){
      const item=items[i],rec=manifest.images[i],prefix='photo_'+String(i+1).padStart(2,'0');
      const annotated=has('annotations')&&guidedReviewEntries(item.result).some(x=>x.annotations.length);
      const original=has('photo')||(annotated&&word)?await inspectionOriginal(item):null;
      originals.push(original);
      if(has('photo')&&original){
        const meta={original_name:item.name,mime_type:original.type||'application/octet-stream',bytes:original.size,sha256:await digestBlob(original)};
        rec.original_photo={...meta};
        if(json){
          const id=prefix+'_original';rec.original_photo.embedded_file_id=id;
          embedded.push({meta:{id,kind:'original_photo',...meta},blob:original});
        }
      }
      if(json&&has('attachments')&&item.result){
        const originalsById=new Map(guidedReviewEntries(item.result,true).map(x=>[x.check_id,x]));
        for(const entry of rec.review_draft?.reviewer_draft?.guided_item_reviews||[]){
          for(const attachment of entry.attachments||[]){
            const raw=originalsById.get(entry.check_id)?.attachments.find(x=>x.id===attachment.id)?.file;
            if(!(raw instanceof Blob)||raw.size!==attachment.bytes||await digestBlob(raw)!==attachment.sha256)throw Error('附件原件缺失或校验失败：'+attachment.original_name);
            const id=prefix+'_'+entry.check_id+'_'+attachment.id;
            attachment.embedded_file_id=id;
            embedded.push({meta:{id,kind:'attachment',original_name:attachment.original_name,mime_type:attachment.mime_type||'application/octet-stream',bytes:attachment.bytes,sha256:attachment.sha256},blob:raw});
          }
        }
      }
    }
    const suffix=options.scope==='batch'?'批量':'单张',stamp=new Date().toISOString().slice(0,10);
    const name='EHS_'+suffix+'_检查记录_'+stamp,outputs=[];
    if(word){
      const doc=await makeInspectionReport(manifest,items,options,originals);
      outputs.push({file:doc.file,name:name+'.docx',kind:'word',imageParts:doc.images,
        note:'正文、表格及图片来自即将下载的独立 DOCX。图片为显示副本，非图片附件仅列目录；最终分页以桌面版 Word 为准。'});
    }
    if(json){
      const doc=await makeEmbeddedInspectionJSON(manifest,embedded);
      outputs.push({file:doc.file,name:name+'.json',kind:'json',previewText:doc.previewText,
        note:doc.embeddedCount?'JSON 内嵌 '+doc.embeddedCount+' 份原始文件。预览仅省略冗长的 Base64 字符串，下载包含完整编码，可按 SHA-256 校验恢复。':'以下是所选结构化记录的 JSON 预览，无内嵌原始文件。'});
    }
    let accepted=false;
    if(outputs.length===1)accepted=await EHSExportPreview.download(outputs[0]);
    else if(outputs.length>1){
      const file=await EHSOfflineZip.create(outputs.map(x=>({name:x.name,data:x.file})),{reportBundle:true});
      accepted=await EHSExportPreview.download({file,name:name+'.zip',kind:'bundle',files:outputs,
        note:'已选多种格式，将一次性下载一个 ZIP，内含独立 DOCX 和 JSON。请切换查看每份文件的预览。'});
    }else throw Error('请选择至少一种下载格式');
    if(accepted){
      const complete=options.sections.length===INSPECTION_EXPORT_SECTIONS.length;
      // A full JSON carries the original selected evidence (not just names).
      // A Word report or partial selection must not be marked as a full backup.
      if(complete&&json){items.forEach(x=>{if(x.ref)markReviewProtected(x.ref,x.revision,'exported')});window.EHSOffline?.markLocalExported(localProtection);}
      status.textContent='已生成 '+(outputs.length>1?'Word + JSON ZIP 下载包':word?'Word DOCX 下载文件':'JSON 下载文件')+'。'+(!complete||!json?' 部分报告不等于完整备份。':'');
    }else status.textContent='已取消下载，可继续修改检查记录。';
  }catch(error){status.textContent='下载失败：'+String(error.message||error);window.alert(status.textContent);}
  finally{inspectionDownloadBusy=false;}
}

function setup(){
  initShellNavigation();
  $('modeSample').addEventListener('click',()=>setMode('sample'));$('modeUpload').addEventListener('click',()=>setMode('upload'));
  initSidebarPin();
  initDialogs();
    $('changeImageBtn').addEventListener('click',()=>{
    if(ui.busy)return;
    document.querySelector('.workspace').classList.toggle('picker-open');
    if(document.querySelector('.workspace').classList.contains('picker-open')){
      $('evidenceChooser').scrollIntoView({behavior:'smooth',block:'nearest'});
      $('modeSample').focus();
    }
  });
  $('reanalyzeQuickBtn').addEventListener('click',()=>{void prepareQuickReanalysis();});

  document.querySelectorAll('.sample-tile').forEach(el=>el.addEventListener('click',()=>selectSample(el.dataset.id)));
  $('uploadInput').addEventListener('change',ev=>{receiveFiles(ev.target.files);ev.target.value='';});
  const dz=$('dropZone');dz.addEventListener('dragover',ev=>{ev.preventDefault();dz.classList.add('drag');});
  dz.addEventListener('dragleave',()=>dz.classList.remove('drag'));
  dz.addEventListener('drop',ev=>{ev.preventDefault();dz.classList.remove('drag');receiveFiles(ev.dataTransfer.files);});
  $('rightsConfirm').addEventListener('change',updateButton);$('remoteConsent').addEventListener('change',updateButton);
  $('analyzeBtn').addEventListener('click',analyze);
  $('retryBtn').addEventListener('click',()=>{
    if(ui.mode==='upload')window.EHSOffline?.requeueSelected(ui.activeUpload);
    else if(window.confirm('上次模型请求可能已产生费用。再次分析可能重复计费，是否继续？'))void analyze();
  });
  $('stopQueueBtn').addEventListener('click',()=>{if(ui.batchRunning){ui.stopAfterCurrent=true;text('stopQueueBtn','已申请停止：当前张完成后暂停');}});
  $('resetBatchBtn').addEventListener('click',()=>{
    if(ui.batchItems.length && !window.confirm('结束当前批次？本机历史记录会保留，可稍后恢复。'))return;
    resetInspection();
  });
  $('downloadBatchBtn').addEventListener('click',()=>{void openInspectionDownload('batch')});
  $('downloadBtn').addEventListener('click',()=>{void openInspectionDownload('current')});
  $('downloadReviewZipBtn').addEventListener('click',()=>{void downloadCurrentReviewZip()});
  $('removePreviewBtn').addEventListener('click',()=>{void removeUploadPhoto(ui.activeUpload)});
  $('reviewNotes').addEventListener('input',refreshReviewSaveIndicators);
  $('resetBtn').addEventListener('click',()=>{
    if(ui.mode==='upload' && ui.batchItems.length && !window.confirm('结束本轮？本机历史记录会保留。'))return;
    resetInspection();
  });
  $('refreshStatus').addEventListener('click',()=>{void refreshStatus({manual:true});});
  $('ragSearchBtn').addEventListener('click',previewRagSearch);
  $('ragQuery').addEventListener('keydown',e=>{if(e.key==='Enter')previewRagSearch();});
  $('providerDefault').addEventListener('click',()=>{ui.providerMode='default';$('remoteConsent').checked=false;clearResults();renderProviderMode();});
  $('providerVisitor').addEventListener('click',()=>{ui.providerMode='visitor';$('remoteConsent').checked=false;clearResults();renderProviderMode();});
  $('defaultModel').addEventListener('change',()=>{$('remoteConsent').checked=false;clearResults();renderProviderMode();});
  $('visitorProvider').addEventListener('change',()=>{$('remoteConsent').checked=false;updateProviderHint();renderProviderMode();});
  $('visitorModel').addEventListener('input',()=>{$('remoteConsent').checked=false;renderProviderMode();});
  $('visitorApiKey').addEventListener('input',renderProviderMode);
  for(const id of ['providerDefault','providerVisitor','defaultModel','visitorProvider','visitorModel','visitorApiKey']){
    const el=$(id);
    el.addEventListener(el.tagName==='BUTTON'?'click':el.tagName==='SELECT'?'change':'input',()=>{
      statusOutput('模型或 API 配置已变更，请点击重新检测。','warning');
    });
  }
  setWorkspacePhase('idle');
  updatePreview();
  const url=new URL(location.href);
  const requested=url.searchParams.get('settings')==='1'?'api':url.searchParams.get('model')==='1'?'model':'';
  if(requested){
    requestDialog(requested);
    url.searchParams.delete('settings');url.searchParams.delete('model');
    history.replaceState(null,'',url.pathname+url.search+url.hash);
  }
  void refreshStatus();
  window.addEventListener('pageshow',event=>{
    if(event.persisted){ui.accessCode=readAccessCode();void refreshStatus({manual:true});}
  });
}
window.addEventListener('DOMContentLoaded',setup);
