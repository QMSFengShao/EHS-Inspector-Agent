/* EHS Inspector v0.5.1: offline-first inspection records.
 * Never store API keys/access codes/remote transmission consent.
 * On an interrupted, potentially chargeable request: mark outcome UNKNOWN,
 * require explicit human requeue; never auto-repeat a paid API call.
 */
'use strict';
window.EHSOffline=(()=>{
  const $=id=>document.getElementById(id);
  const store=window.EHSLocalStore;
  let activeId=null,createdAt='',restoring=false,ready=false;
  let saveChain=Promise.resolve(),noteTimer=null,lastSaveError=null;
  let installed=false,removingPhoto=false;
  let archived=false,archiveReason='',parentInspectionId=null;
  const revisions=new Map(),savedKeys=new Map(),exportedKeys=new Map(),listedRevisions=new Map();
  const expected=id=>revisions.has(id)?revisions.get(id):null;
  const revisionOf=x=>Number.isSafeInteger(x?.revision)?x.revision:0;
  function snapshotKey(snapshot){
    if(!snapshot)return null;
    // Evidence bytes are immutable File/Blob objects; all editable metadata
    // and attachment identities/hashes are part of the snapshot signature.
    return JSON.stringify({archived:Boolean(snapshot.archived),archiveReason:snapshot.archiveReason||'',items:snapshot.items.map(item=>({...item,
      file:{name:item.fileName,type:item.fileType,bytes:item.file?.size,lastModified:item.fileLastModified}}))});
  }
  function exportProtection(snapshot=capture()){
    return snapshot&&snapshot.id===activeId?{id:snapshot.id,key:snapshotKey(snapshot)}:null;
  }
  function markLocalExported(protection){
    if(protection)exportedKeys.set(protection.id,protection.key);
  }
  function hasUnsavedLocal(){
    if(restoring||ui.mode!=='upload'||!ui.batchItems.length)return false;
    const snapshot=capture();
    if(!snapshot)return true;
    const key=snapshotKey(snapshot);
    return savedKeys.get(snapshot.id)!==key&&exportedKeys.get(snapshot.id)!==key;
  }
  function setStatus(message,kind='neutral'){
    const el=$('localStoreStatus');
    if(el){el.textContent=message;el.dataset.kind=kind;}
    if($('localStoreError'))$('localStoreError').textContent=kind==='error'
      ?'本机自动保存失败：'+message+'。请先导出完整备份，勿直接关闭页面。':'';
    if(typeof refreshReviewSaveIndicators==='function')refreshReviewSaveIndicators();
  }
  function capture(){
    if(!activeId || ui.mode!=='upload'||!ui.batchItems.length)return null;
    if(ui.activeUpload>=0 && ui.batchItems[ui.activeUpload])
      ui.batchItems[ui.activeUpload].notes=$('offlineManualNotes').value;
    return {
      schemaVersion:1,id:activeId,createdAt,updatedAt:new Date().toISOString(),
      activeIndex:ui.activeUpload,source:'user_uploaded_local_evidence',archived,archiveReason,parentInspectionId,
      items:ui.batchItems.map(item=>({
        file:item.file,fileName:item.file.name,fileType:item.file.type,
        fileLastModified:item.file.lastModified,status:item.status,
        result:item.result?structuredClone(item.result):null,error:item.error||'',notes:item.notes||'',
        progress:item.progress||null,attempts:item.attempts||0,previousAttemptId:item.previousAttemptId||null
      })),
      caveat:'Preliminary AI risk leads; human professional verification required'
    };
  }
  // Keep the live result reference and the revision captured for this
  // particular save/export, so asynchronous completion cannot protect
  // an edit made after the snapshot.
  function protectionEntries(snapshot){
    if(!snapshot||snapshot.id!==activeId||ui.mode!=='upload')return [];
    return snapshot.items.flatMap((item,index)=>{
      const result=ui.batchItems[index]?.result;
      return item.result&&result?[{result,revision:reviewRevision(item.result,item.notes)}]:[];
    });
  }
  function protectEntries(entries,kind){
    entries.forEach(entry=>markReviewProtected(entry.result,entry.revision,kind));
  }
  function queueSnapshot(snapshot){
    if(!snapshot)return saveChain;
    const protection=protectionEntries(snapshot),key=snapshotKey(snapshot);
    setStatus('正在保存原始照片与检查记录…','saving');
    // Capture snapshot *before* serializing, so switching to a new batch
    // cannot overwrite a previous unsaved batch in the pending save queue.
    saveChain=saveChain.catch(()=>{}).then(async()=>{
      if(savedKeys.get(snapshot.id)===key){
        protectEntries(protection,'saved');
        lastSaveError=null;
        if(activeId===snapshot.id)setStatus('已保存到本机浏览器','saved');
        return true;
      }
      const meta=await store.put(snapshot,expected(snapshot.id));
      revisions.set(snapshot.id,meta.revision);savedKeys.set(snapshot.id,key);
      protectEntries(protection,'saved');
      lastSaveError=null;
      if(activeId===snapshot.id)setStatus('已保存到本机浏览器 · '+new Date().toLocaleTimeString(),'saved');
      await refreshList();
      return true;
    }).catch(error=>{
      lastSaveError=error;
      setStatus((error?.name||'StorageError')+'：'+String(error?.message||error),'error');
      return false;
    });
    return saveChain;
  }
  function saveNow(){
    if(removingPhoto)return saveChain;
    if(noteTimer){clearTimeout(noteTimer);noteTimer=null;}
    return queueSnapshot(capture());
  }
  function scheduleSave(){
    if(restoring||removingPhoto||!activeId)return;
    if(noteTimer)clearTimeout(noteTimer);
    noteTimer=setTimeout(()=>{noteTimer=null;void saveNow();},250);
  }
  async function removePhotoFromSession(index,nextIndex,keepHistory){
    if(restoring||removingPhoto||!ready||!activeId)return false;
    const snapshot=capture();
    if(!snapshot||!snapshot.items[index])return false;
    const protection=protectionEntries(snapshot),removed=snapshot.items[index];
    const items=snapshot.items.filter((_,i)=>i!==index),stamp=new Date().toISOString();
    const remaining=items.length?{...snapshot,items,activeIndex:Math.max(0,nextIndex),updatedAt:stamp,archived:false,archiveReason:''}:null;
    const archive=keepHistory?{...snapshot,id:remaining?crypto.randomUUID():snapshot.id,items:[removed],activeIndex:0,updatedAt:stamp,archived:true,archiveReason:'removed',parentInspectionId:snapshot.id}:null;
    removingPhoto=true;
    if(noteTimer){clearTimeout(noteTimer);noteTimer=null;}
    setStatus('正在更新本机照片记录…','saving');
    saveChain=saveChain.catch(()=>{}).then(async()=>{
      const meta=await store.replaceAfterPhotoRemoval(snapshot.id,remaining,archive,expected(snapshot.id));
      if(remaining){revisions.set(snapshot.id,meta.revision);savedKeys.set(snapshot.id,snapshotKey(remaining));archived=false;archiveReason='';}
      else{revisions.delete(snapshot.id);savedKeys.delete(snapshot.id);exportedKeys.delete(snapshot.id);}
      if(activeId===snapshot.id&&!remaining){activeId=null;createdAt='';archived=false;archiveReason='';parentInspectionId=null;}
      protectEntries(protection,'saved');
      lastSaveError=null;
      setStatus(archive?'照片已从本轮移除，原始证据及检查记录已保留在本机历史':'照片已从本轮移除','saved');
      return true;
    }).catch(error=>{
      lastSaveError=error;setStatus('移除照片失败：'+String(error?.message||error),'error');return false;
    });
    try{return await saveChain;}finally{removingPhoto=false;}
  }
  async function archiveAndRequeue(index){
    if(restoring||removingPhoto||!ready||!activeId)return null;
    const snapshot=capture(),old=snapshot?.items[index];
    if(!old?.result)return null;
    const stamp=new Date().toISOString(),archiveId=crypto.randomUUID();
    const archive={...snapshot,id:archiveId,items:[old],activeIndex:0,updatedAt:stamp,
      archived:true,archiveReason:'reanalysis',parentInspectionId:snapshot.id};
    const pending={...old,status:'pending',result:null,error:'',notes:'',progress:null,previousAttemptId:archiveId};
    const remaining={...snapshot,items:snapshot.items.map((x,i)=>i===index?pending:x),updatedAt:stamp,archived:false,archiveReason:''};
    removingPhoto=true;
    if(noteTimer){clearTimeout(noteTimer);noteTimer=null;}
    setStatus('正在原子归档上一版检查记录…','saving');
    saveChain=saveChain.catch(()=>{}).then(async()=>{
      const meta=await store.replaceAfterPhotoRemoval(snapshot.id,remaining,archive,expected(snapshot.id));
      revisions.set(snapshot.id,meta.revision);savedKeys.set(snapshot.id,snapshotKey(remaining));
      archived=false;archiveReason='';lastSaveError=null;
      setStatus('已保留上一版完整审核与原件，新分析尚未提交','saved');
      return archiveId;
    }).catch(error=>{
      lastSaveError=error;setStatus('归档失败，未重新排队：'+String(error?.message||error),'error');return null;
    });
    try{return await saveChain;}finally{removingPhoto=false;void refreshList();}
  }
  async function beforeReplace(){
    if(restoring||!activeId||!hasUnsavedLocal())return true;
    if(await saveNow()===true&&!hasUnsavedLocal())return true;
    window.alert('当前照片或记录尚未安全保存。请先导出当前完整证据 ZIP，再切换或结束本轮。');
    return false;
  }
  function onReceiveFiles(){
    if(restoring)return;
    activeId=crypto.randomUUID();archived=false;archiveReason='';parentInspectionId=null;
    revisions.set(activeId,null);
    createdAt=new Date().toISOString();
    ui.batchItems.forEach(x=>{x.progress=null;x.attempts=0;});
    void saveNow();
  }
  function onModeChange(mode){
    if(restoring)return;
    if(mode!=='upload'){activeId=null;archived=false;archiveReason='';parentInspectionId=null;}
    setStatus(activeId?'正在保存记录…':'历史检查仍在本机；可从列表恢复','neutral');
    void refreshList();
  }
  function onReset(){
    if(restoring)return;
    activeId=null;archived=false;archiveReason='';parentInspectionId=null;
    createdAt='';
    if(noteTimer){clearTimeout(noteTimer);noteTimer=null;}
    setStatus('本轮已结束，历史记录仍保留在本机，可随时恢复或删除','neutral');
    void refreshList();
  }
  function onBatchChange(){
    if(restoring||!activeId)return;
    void saveNow();
  }
  function onProgress(evt){
    if(ui.mode!=='upload'||!activeId||ui.activeUpload<0)return;
    const item=ui.batchItems[ui.activeUpload];
    if(!item)return;
    if(['stage','stage_done','progress','partial_error'].includes(evt.event)){
      item.progress={
        step:evt.step||item.progress?.step||0,
        lastEvent:evt.event,updatedAt:new Date().toISOString(),
        stepCompleted:evt.event==='stage_done' ? evt.step : item.progress?.stepCompleted||0,
        current:evt.current??item.progress?.current??null,
        total:evt.total??item.progress?.total??null,
        sceneTags:evt.scene_tags??item.progress?.sceneTags??null,
        visibleObjects:evt.visible_objects??item.progress?.visibleObjects??null,
        partialError:evt.event==='partial_error'
      };
      scheduleSave();
    }
  }
  function normalizeItem(saved){
    const original=saved.file;
    const file=original instanceof File?original:new File([original],saved.fileName||'restored-image.jpg',{
      type:saved.fileType||original?.type||'application/octet-stream',
      lastModified:saved.fileLastModified||Date.now()
    });
    const status=(saved.status==='running'||saved.status==='uncertain')?'uncertain'
      :(saved.status==='done'&&saved.result?'done'
      :saved.status==='failed'?'failed':'pending');
    return {file,status,result:saved.result||null,
      error:status==='uncertain'
        ?(saved.error||'上次请求中断，服务端结果与费用状态未知。不会自动重新调用模型。')
        :saved.error||'',
      notes:saved.notes||'',progress:saved.progress||null,attempts:saved.attempts||0,previousAttemptId:saved.previousAttemptId||null};
  }
  async function restore(id,{automatic=false,initializing=false}={}){
    if(ui.busy||restoring)return false;
    if(initializing&&(ui.batchItems.length||ui.result))return false;
    const workspace=document.querySelector('.workspace'),wasInert=workspace.inert;
    ui.busy=true;workspace.inert=true;
    try{
      if(!await beforeReplace())return false;
      await saveChain;
      const snapshot=await store.get(id);
      if(!snapshot||snapshot.schemaVersion!==1||!Array.isArray(snapshot.items)||!snapshot.items.length)
        throw new Error('记录不存在或格式不兼容');
      if(snapshot.items.length>8)throw new Error('记录中的照片数量超限');
      restoring=true;ui.busy=false;
      try{
        if(ui.mode!=='upload')await setMode('upload');
        ui.batchItems=snapshot.items.map(normalizeItem);
        ui.batchItems.forEach(item=>{
          if(item.result)markReviewProtected(item.result,reviewRevision(item.result,item.notes),'saved');
        });
        activeId=snapshot.id;createdAt=snapshot.createdAt||snapshot.updatedAt;
        archived=Boolean(snapshot.archived);archiveReason=snapshot.archiveReason||'';parentInspectionId=snapshot.parentInspectionId||null;
        revisions.set(activeId,revisionOf(snapshot));
        const selectedIndex=Math.min(Math.max(0,snapshot.activeIndex||0),ui.batchItems.length-1);
        ui.activeUpload=-1;
        ui.file=ui.batchItems[selectedIndex].file;
        $('rightsConfirm').checked=false;
        $('remoteConsent').checked=false;
        $('visitorApiKey').value='';
        ui.result=null;
        // Reuse the app's original rendering, without re-uploading or reanalyzing.
        showUploadItem(selectedIndex);
        const current=ui.batchItems[ui.activeUpload];
        $('reviewNotes').value=current.notes||'';
        $('offlineManualNotes').value=current.notes||'';
        renderBatch();updateButton();
        // Restored running markers are intentionally shown as uncertain.
        savedKeys.set(activeId,snapshotKey(capture()));
        exportedKeys.delete(activeId);
      }finally{restoring=false;}
      setStatus('已恢复本机检查记录 · '+snapshot.items.length+' 张；云端分析需重新授权','saved');
      await refreshList();
      if(!automatic)window.alert('本机检查记录已恢复。中断/失败任务不会自动重试，重新分析可能产生额外费用。');
      return true;
    }catch(error){
      setStatus('恢复失败：'+String(error?.message||error),'error');
      return false;
    }finally{ui.busy=false;workspace.inert=wasInert;renderBatch();updateButton();}
  }
  async function refreshList(){
    if(!ready)return;
    const select=$('savedSessionSelect');
    if(!select)return;
    try{
      const previous=select.value;
      const list=await store.list();
      listedRevisions.clear();list.forEach(x=>listedRevisions.set(x.id,revisionOf(x)));
      select.replaceChildren();
      if(!list.length)select.append(new Option('没有已保存的检查记录',''));
      else list.forEach(item=>{
        const date=(item.updatedAt||'').slice(0,16).replace('T',' ');
        select.append(new Option(date+' · '+(item.archived?(item.archiveReason==='reanalysis'?'历史分析版本 · ':'已移除照片 · '):'')+item.name+' ('+item.completed+'/'+item.imageCount+' 已完成)',item.id));
      });
      if(list.some(x=>x.id===previous))select.value=previous;
      else if(activeId&&list.some(x=>x.id===activeId))select.value=activeId;
      $('restoreSavedBtn').disabled=!list.length||ui.busy;
      $('deleteSavedBtn').disabled=!list.length||ui.busy;
      $('storageCount').textContent=list.length+' 份本机记录';
    }catch(error){setStatus('读取历史列表失败：'+String(error),'error');}
  }
  async function beforeRun(){
    if(ui.mode!=='upload')return true;
    if(!ready||!activeId){setStatus('本机存储尚未初始化或未建立检查记录，请稍后重试','error');return false;}
    const ok=await saveNow();
    if(!ok || lastSaveError){
      failRunning('原始照片或记录未能可靠保存，本次未向模型发送请求。请检查本机剩余容量并导出备份。');
      return false;
    }
    if(!navigator.onLine){
      failRunning('当前设备处于离线状态。原图和记录已保存，本次未调用模型；网络恢复后请手动开始分析。');
      return false;
    }
    return true;
  }
  async function beforePaidRequest(){
    const item=ui.batchItems[ui.activeUpload];
    if(item)item.attempts=(item.attempts||0)+1;
    // Persist the "potentially chargeable request in progress" marker
    // BEFORE fetch. Crashes and reconnects therefore never auto-replay it.
    const ok=await saveNow();
    if(!ok)throw new Error('本地保存未完成，取消付费模型请求。');
  }
  function requeueSelected(index){
    if(ui.busy)return false;
    const items=ui.batchItems;
    const targets=typeof index==='number'?[items[index]]:items.filter(x=>x.status==='failed'||x.status==='uncertain');
    const valid=targets.filter(x=>x&&['failed','uncertain'].includes(x.status));
    if(!valid.length)return false;
    if(!window.confirm('上次请求可能已经产生 API 费用。再次提交可能重复计费，且不会复用上次已完成的推理。\n确定要将 '+valid.length+' 张重新设为待分析吗？'))return false;
    for(const item of valid){
      item.status='pending';item.error='';item.progress=null;
    }
    renderBatch();
    if(typeof index==='number')showUploadItem(index);
    void saveNow();
    window.alert('已重新排队，但没有自动发送。请重新确认上传授权与云端数据传输授权，再手动点击开始分析。');
    return true;
  }
  async function deleteSelected(){
    const id=$('savedSessionSelect').value;
    if(!id||ui.busy)return;
    if(!window.confirm('永久删除当前浏览器中的所选检查记录及原始照片？此操作不能撤销。请先导出 ZIP 备份。'))return;
    const selectedRevision=activeId===id?undefined:listedRevisions.get(id);
    const workspace=document.querySelector('.workspace'),wasInert=workspace.inert;
    ui.busy=true;workspace.inert=true;
    try{
      await saveChain;
      await store.remove(id,activeId===id?expected(id):selectedRevision);
      revisions.delete(id);savedKeys.delete(id);exportedKeys.delete(id);
      if(activeId===id){activeId=null;ui.batchItems=[];ui.busy=false;await resetInspection();}
      await refreshList();
      setStatus('已从当前浏览器删除所选记录','neutral');
    }catch(error){setStatus('删除失败：'+String(error),'error');}
    finally{ui.busy=false;workspace.inert=wasInert;renderBatch();updateButton();}
  }
  async function exportFullBackup(){
    if(ui.busy)return;
    const selected=$('savedSessionSelect').value;
    const snapshot=(activeId&&ui.mode==='upload'&&(hasUnsavedLocal()||!selected||selected===activeId))
      ?capture() : await store.get(selected);
    if(!snapshot?.items?.length){window.alert('没有可导出的检查照片');return;}
    const protection=protectionEntries(snapshot),localProtection=exportProtection(snapshot);
    const button=$('exportBackupBtn');button.disabled=true;
    setStatus('正在整理原图、复核备注及完整 JSON；整个过程不上传服务器…','saving');
    try{
      const entries=[],manifest={product:'EHS Inspector Agent',
        schema_version:1,exported_at:new Date().toISOString(),
        inspection_id:snapshot.id,created_at:snapshot.createdAt,
        source:'local_browser_indexeddb',human_review_required:true,
        api_keys_included:false,images:[]};
      for(const [index,item] of snapshot.items.entries()){
        const file=item.file;
        if(!(file instanceof Blob))throw new Error('原始图像数据缺失');
        const safe=(item.fileName||'photo.jpg').replace(/[\\/:*?"<>|]/g,'_').slice(0,100);
        const fileName='photo_'+String(index+1).padStart(2,'0')+'_'+safe;
        const bytes=await file.arrayBuffer();
        const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)))
          .map(x=>x.toString(16).padStart(2,'0')).join('');
        entries.push({name:fileName,data:file});
        const reviewerDraft=item.result?makeReviewerDraft(item.result,item.notes):null;
        if(reviewerDraft)await appendReviewEvidenceToZip(entries,item.result,file,'photo_'+String(index+1).padStart(2,'0'),reviewerDraft);
        manifest.images.push({index:index+1,file_name:fileName,original_name:item.fileName,
          sha256:digest,bytes:file.size,status:item.status,
          review_draft:item.result?{...item.result,reviewer_draft:reviewerDraft}:null,
          manual_notes:item.notes||'',progress:item.progress||null,
          failure:item.error||null,attempts:item.attempts||0,previous_attempt_id:item.previousAttemptId||null});
      }
      entries.unshift({name:'inspection_manifest.json',data:JSON.stringify(manifest,null,2)});
      const zip=await window.EHSOfflineZip.create(entries);
      const accepted=await EHSExportPreview.download({file:zip,name:'EHS_Inspection_'+snapshot.id.slice(0,8)+'_Local_Backup.zip',kind:'zip',entries,manifestText:entries[0].data});
      if(accepted){
        protectEntries(protection,'exported');markLocalExported(localProtection);
        setStatus('ZIP 备份已生成（含原图、附件原件、哈希、AI 结果、人工复核及标注）','saved');
      }else setStatus('已取消 ZIP 导出，本机记录不受影响','neutral');
    }catch(error){setStatus('ZIP 导出失败：'+String(error),'error');}
    finally{button.disabled=false;}
  }
  async function requestPersistentStorage(){
    try{
      const accepted=await store.requestPersistence();
      window.alert(accepted
        ?'浏览器已允许持久存储。这仍不能替代定期导出原图 ZIP 备份。'
        :'浏览器未授予持久存储权限。IndexedDB 仍可使用，但浏览器清理数据时记录可能丢失；建议导出 ZIP。');
    }catch(error){window.alert('持久存储权限请求失败：'+String(error));}
  }
  function updateNetworkState(){
    const banner=$('offlineNetworkBanner');
    if(!banner)return;
    const offline=!navigator.onLine;
    banner.classList.toggle('hidden',!offline);
    if(!offline && typeof refreshStatus==='function')void refreshStatus();
  }
  async function initialize(){
    if(installed)return;installed=true;
    const notes=$('reviewNotes'),offlineNotes=$('offlineManualNotes');
    const sync=(source,target)=>()=>{
      target.value=source.value;
      if(ui.mode==='upload'&&ui.activeUpload>=0&&ui.batchItems[ui.activeUpload])
        ui.batchItems[ui.activeUpload].notes=source.value;
      scheduleSave();
    };
    notes?.addEventListener('input',sync(notes,offlineNotes));
    offlineNotes?.addEventListener('input',sync(offlineNotes,notes));
    [notes,offlineNotes].forEach(x=>{
      x?.addEventListener('change',()=>{void saveNow();});
      x?.addEventListener('blur',()=>{void saveNow();});
    });
    $('restoreSavedBtn')?.addEventListener('click',()=>{void restore($('savedSessionSelect').value);});
    $('deleteSavedBtn')?.addEventListener('click',()=>{void deleteSelected();});
    $('exportBackupBtn')?.addEventListener('click',()=>{void exportFullBackup();});
    $('retryFailedBtn')?.addEventListener('click',()=>requeueSelected());
    $('persistStorageBtn')?.addEventListener('click',()=>{void requestPersistentStorage();});
    window.addEventListener('online',updateNetworkState);
    window.addEventListener('offline',updateNetworkState);
    document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden')void saveNow();});
    // Do not install any network auto-resubmission handler.
    try{
      await store.list();
      ready=true;
      await refreshList();
      const records=await store.list();
      const latestActive=records.find(record=>!record.archived);
      if(latestActive)await restore(latestActive.id,{automatic:true,initializing:true});
      else setStatus('本机自动保存已启用 · 待选择现场照片','saved');
    }catch(error){
      ready=false;lastSaveError=error;
      setStatus('浏览器本地数据库不可用：'+String(error?.message||error),'error');
    }
    updateNetworkState();
    if('serviceWorker' in navigator){
      navigator.serviceWorker.register('/offline-sw.js',{scope:'/'})
        .catch(()=>{ /* Browser may disallow service workers: local evidence still works. */});
    }
  }
  return Object.freeze({
    initialize,onReceiveFiles,onBatchChange,onModeChange,onReset,
    beforeReplace,onProgress,saveNow,beforeRun,beforePaidRequest,
    onGuidedReviewChange:scheduleSave,
    requeueSelected,exportFullBackup,removePhotoFromSession,archiveAndRequeue,refreshHistory:refreshList,
    hasUnsavedLocal,exportProtection,markLocalExported,
    get activeId(){return activeId;},get ready(){return ready;},
    testRestore:restore,testList:()=>store.list()
  });
})();
document.addEventListener('DOMContentLoaded',()=>{void window.EHSOffline.initialize();});