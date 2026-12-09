// Offline cache for the Dutch practice app. Files in a/ and c/ are content-addressed,
// so an update only downloads what changed.
const VERSION = 'nl-__VERSION__';
const FILES = __FILES__;

// Files are downloaded a few at a time, and a failed download is tried again,
// so one network hiccup does not throw away a whole update.
async function fetchOk(f) {
  let err;
  for (let i = 0; i < 4; i++) {
    try {
      const res = await fetch(new Request(f, { cache: 'reload' }));
      if (res.ok) return res;
      err = new Error(f + ': ' + res.status);
    } catch (e) { err = e; }
    await new Promise((r) => setTimeout(r, 1000 * (i + 1)));
  }
  throw err;
}

self.addEventListener('install', (e) => {
  e.waitUntil((async () => {
    const cache = await caches.open(VERSION);
    const old = await Promise.all((await caches.keys()).filter((k) => k !== VERSION).map((k) => caches.open(k)));
    let done = 0, shown = 0;
    const report = async () => {
      for (const c of await self.clients.matchAll({ includeUncontrolled: true })) c.postMessage({ type: 'progress', done, total: FILES.length });
    };
    const one = async (f) => {
      if (/^(a|c)\//.test(f)) {
        if (await cache.match(f)) return;   // kept from an earlier, interrupted download
        for (const oc of old) { const hit = await oc.match(f); if (hit) { await cache.put(f, hit); return; } }
      }
      await cache.put(f, await fetchOk(f));
    };
    const queue = FILES.slice();
    const worker = async () => {
      while (queue.length) {
        await one(queue.shift());
        if (++done - shown >= 20) { shown = done; report(); }
      }
    };
    await Promise.all([1, 2, 3, 4, 5, 6].map(worker));
    await report();
    // Switch to the new version as soon as it is complete; open pages reload themselves.
    self.skipWaiting();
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
