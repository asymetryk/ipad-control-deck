'use strict';
// Network first, so updates show at once. The saved copy is only for when the Mac is offline.
const CACHE = 'deck-17';
const SHELL = ['/', '/app.js', '/icons.js', '/style.css', '/manifest.webmanifest', '/icon-180.png', '/icon-512.png'];
self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys()
  .then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  if (u.pathname.startsWith('/icon/')) {
    // App icons carry a version in the address, so a saved copy never goes stale.
    return e.respondWith((async () => {
      const cache = await caches.open(CACHE), hit = await cache.match(e.request.url);
      if (hit) return hit;
      const r = await fetch(e.request);
      if (r.ok) await cache.put(e.request.url, r.clone());
      return r;
    })());
  }
  if (!SHELL.includes(u.pathname)) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const r = await fetch(e.request, { signal: AbortSignal.timeout(2500) });
      if (!r.ok) throw new Error('bad');
      await cache.put(u.pathname, r.clone());
      return r;
    } catch { return (await cache.match(u.pathname)) || Response.error(); }
  })());
});
