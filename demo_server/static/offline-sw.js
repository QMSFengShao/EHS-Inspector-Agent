/* Offline app shell only. Never cache /api/, uploaded images, API keys or analysis.
   Complete, immutable app shell; failed updates leave the previous shell active. */
'use strict';
const CACHE='ehs-offline-shell-20261125-zh-r20-audit-repair';
const ASSETS=new Set([
  '/','/workbench','/assets/app.css','/assets/app.js',
  '/assets/workbench.css','/assets/workbench.js',
  '/assets/offline.css','/assets/offline_store.js',
  '/assets/offline_zip.js','/assets/offline_integration.js',
  '/samples/scene-01','/samples/scene-02','/samples/scene-03'
]);
self.addEventListener('install',event=>{
  event.waitUntil((async()=>{
    try{
      const cache=await caches.open(CACHE);
      // Await ALL requests even when a resource fails, then discard staging.
      const results=await Promise.allSettled([...ASSETS].map(async path=>{
        const resp=await fetch(path,{cache:'no-store'});
        if(!resp.ok)throw new Error('Incomplete shell: '+path);
        await cache.put(path,resp);
      }));
      if(results.some(x=>x.status!=='fulfilled'))throw new Error('Incomplete offline shell');
      for(const path of ASSETS)if(!await cache.match(path))throw new Error('Missing cached resource: '+path);
      // No skipWaiting: allow existing clients to finish using the prior shell.
    }catch(error){await caches.delete(CACHE);throw error;}
  })());
});
self.addEventListener('activate',event=>{
  event.waitUntil((async()=>{
    const names=await caches.keys();
    await Promise.all(names.filter(n=>n.startsWith('ehs-offline-shell-')&&n!==CACHE)
      .map(n=>caches.delete(n)));
    await self.clients.claim();
  })());
});
self.addEventListener('fetch',event=>{
  const req=event.request;
  if(req.method!=='GET')return;
  const url=new URL(req.url);
  if(url.origin!==self.location.origin||url.pathname.startsWith('/api/')||!ASSETS.has(url.pathname))return;
  event.respondWith((async()=>{
    const cache=await caches.open(CACHE);
    const cached=await cache.match(url.pathname);
    if(cached)return cached;
    // A missing entry in an active shell must not mix a newer release into it.
    return new Response('Offline shell incomplete. Close EHS tabs and reload after reconnecting.',{status:503,headers:{'Content-Type':'text/plain; charset=utf-8'}});
  })());
});
