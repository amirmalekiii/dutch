// Offline cache for the Dutch practice app. Files in a/ and c/ are content-addressed,
// so an update only downloads what changed.
const VERSION = 'nl-__VERSION__';
const FILES = __FILES__;

self.addEventListener('install', (e) => {
  e.waitUntil((async () => {
    const cache = await caches.open(VERSION);
    const old = (await caches.keys()).filter((k) => k !== VERSION);
    let done = 0;
    const report = async () => {
      for (const c of await self.clients.matchAll({ includeUncontrolled: true })) c.postMessage({ type: 'progress', done, total: FILES.length });
    };
    for (const f of FILES) {
      if (++done % 20 === 0) report();
      if (/^(a|c)\//.test(f)) {
        let hit = await cache.match(f);
        for (const k of old) { if (hit) break; hit = await (await caches.open(k)).match(f); }
        if (hit) { await cache.put(f, hit); continue; }
      }
      await cache.add(new Request(f, { cache: 'reload' }));
    }
    await report();
  })());
});

self.addEventListener('activate', (e) => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k !== VERSION) await caches.delete(k);
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (e) => {
  if (e.request.method !== 'GET') return;
  e.respondWith((async () => {
    const hit = await caches.match(e.request, { ignoreSearch: true });
    return hit || fetch(e.request);
  })());
});

self.addEventListener('message', (e) => {
  if (e.data === 'skip') self.skipWaiting();
  if (e.data === 'version' && e.source) e.source.postMessage({ version: VERSION, files: FILES.length });
});
