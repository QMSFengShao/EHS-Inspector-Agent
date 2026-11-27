/* EHS Inspector v0.5.1 — browser-local evidence store.
   IndexedDB is origin-scoped and remains on this device/browser profile.
   No model API keys, access codes or remote consent are ever persisted here.
   A saved inspection is not an encrypted enterprise archive. Export ZIP backups.
*/
'use strict';
window.EHSLocalStore=(()=>{
  const DB_NAME='ehs-inspector-local-inspections-v1';
  const VERSION=2; // Close legacy connections; reject pre-revision clients.
  const RECORDS='inspections',META='inspection-index';
  let connection=null;
  function req(request){
    return new Promise((resolve,reject)=>{
      request.onsuccess=()=>resolve(request.result);
      request.onerror=()=>reject(request.error||new Error('IndexedDB request failed'));
    });
  }
  function open(){
    if(!('indexedDB' in window))return Promise.reject(new Error('浏览器不支持 IndexedDB'));
    if(connection)return connection;
    connection=new Promise((resolve,reject)=>{
      const r=indexedDB.open(DB_NAME,VERSION);let abandoned=false;
      r.onupgradeneeded=()=>{
        const db=r.result;
        if(!db.objectStoreNames.contains(RECORDS))db.createObjectStore(RECORDS,{keyPath:'id'});
        if(!db.objectStoreNames.contains(META))db.createObjectStore(META,{keyPath:'id'});
      };
      r.onsuccess=()=>{
        const db=r.result;
        if(abandoned){db.close();return;}
        db.onversionchange=()=>{db.close();connection=null;};
        resolve(db);
      };
      r.onerror=()=>reject(r.error||new Error('Cannot open local inspection store'));
      r.onblocked=()=>{abandoned=true;reject(new Error('请关闭其他正在使用旧版数据库的页面后刷新'));};
    }).catch(error=>{connection=null;throw error;});
    return connection;
  }
  async function transact(storeName,mode,run){
    const db=await open();
    return new Promise((resolve,reject)=>{
      const tx=db.transaction(storeName,mode);
      let value;
      try{value=run(tx.objectStore(storeName),tx);}catch(e){tx.abort();reject(e);return;}
      tx.oncomplete=()=>resolve(value);
      tx.onerror=()=>reject(tx.error||new Error('Local storage operation failed'));
      tx.onabort=()=>reject(tx.error||new Error('Local storage transaction aborted'));
    });
  }
  function snapshotMetadata(snapshot){
    return {id:snapshot.id,createdAt:snapshot.createdAt,
      updatedAt:snapshot.updatedAt,imageCount:snapshot.items?.length||0,
      completed:(snapshot.items||[]).filter(x=>x.status==='done').length,
      revision:revisionOf(snapshot),archiveReason:snapshot.archiveReason||'',archived:Boolean(snapshot.archived),name:snapshot.items?.[0]?.fileName||'未命名现场检查'};
  }
  function revisionOf(snapshot){
    return Number.isSafeInteger(snapshot?.revision)&&snapshot.revision>=0?snapshot.revision:0;
  }
  // Compare and mutate in the SAME readwrite transaction, never from a
  // separate read. null means a new ID; 0 is a pre-upgrade record.
  async function mutate(id,expected,operation){
    if(typeof id!=='string'||!id)throw new TypeError('A valid inspection ID is required');
    if(expected!==null&&(!Number.isSafeInteger(expected)||expected<0))throw new TypeError('Expected inspection revision required');
    const db=await open();
    return new Promise((resolve,reject)=>{
      const tx=db.transaction([RECORDS,META],'readwrite');
      const records=tx.objectStore(RECORDS),meta=tx.objectStore(META);
      let value,failure;
      const request=records.get(id);
      request.onsuccess=()=>{
        try{
          const current=request.result;
          if((current?revisionOf(current):null)!==expected){
            const error=new Error('记录已被其他页面更新或删除。当前草稿仍在本页，请先导出完整备份，再恢复最新历史记录。');
            error.name='StorageConflictError';throw error;
          }
          const put=(snapshot,isNew=false)=>{
            const next={...snapshot,revision:isNew?1:(expected??0)+1};
            const summary=snapshotMetadata(next);
            if(isNew){records.add(next);meta.add(summary);}
            else{records.put(next);meta.put(summary);}
            return summary;
          };
          value=operation({records,meta,put,current});
        }catch(error){failure=error;tx.abort();}
      };
      tx.oncomplete=()=>resolve(value);
      tx.onerror=()=>reject(failure||tx.error||new Error('Local storage operation failed'));
      tx.onabort=()=>reject(failure||tx.error||new Error('Local storage transaction aborted'));
    });
  }
  async function put(snapshot,expectedRevision=null){
    if(!snapshot||!snapshot.id)throw new TypeError('A valid inspection ID is required');
    return mutate(snapshot.id,expectedRevision,({put})=>put(snapshot,expectedRevision===null));
  }
  async function get(id){
    return transact(RECORDS,'readonly',(s)=>new Promise((resolve,reject)=>{
      const r=s.get(id);r.onsuccess=()=>resolve(r.result||null);r.onerror=()=>reject(r.error);
    })).then(x=>x);
  }
  async function list(){
    const db=await open();
    return new Promise((resolve,reject)=>{
      const tx=db.transaction(META,'readonly');
      const request=tx.objectStore(META).getAll();
      request.onsuccess=()=>{
        resolve((request.result||[]).sort((a,b)=>(b.updatedAt||'').localeCompare(a.updatedAt||'')));
      };
      request.onerror=()=>reject(request.error||new Error('Cannot load inspection list'));
    });
  }
  async function remove(id,expectedRevision){
    return mutate(id,expectedRevision,({records,meta})=>{records.delete(id);meta.delete(id);return true;});
  }
  // Both deletion and reanalysis use this atomic replacement. A stale writer
  // cannot recreate a missing ID or replace a newer active/archived record.
  async function replaceAfterPhotoRemoval(id,remaining,archive,expectedRevision){
    return mutate(id,expectedRevision,({records,meta,put})=>{
      if(remaining&&remaining.id!==id)throw new Error('Invalid replacement ID');
      if(remaining&&archive&&archive.id===id)throw new Error('Archive ID must be distinct');
      if(archive&&archive.id!==id)put(archive,true);
      if(remaining)return put(remaining);
      if(archive&&archive.id===id){put(archive);return null;}
      records.delete(id);meta.delete(id);return null;
    });
  }
  async function estimate(){
    if(!navigator.storage?.estimate)return null;
    return navigator.storage.estimate();
  }
  async function requestPersistence(){
    if(!navigator.storage?.persist) return false;
    return navigator.storage.persist();
  }
  return Object.freeze({put,get,list,remove,replaceAfterPhotoRemoval,estimate,requestPersistence});
})();