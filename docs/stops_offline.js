/* Service worker of docs/stops.html: keeps a copy of each file of that page that was loaded, so that the page and every card opened before
   can be opened again without a connection. With a connection the file from the network always comes first. All other pages are left alone. */
"use strict";
const KEPT = "stops-page", MINE = /\/(stops\.(html|css|js)|stop_plan\.js|stops_index\.json|basemap\.json|(cards|plans)\/\d{3}\.json)$/;
const mine = url => url.origin === self.location.origin && MINE.test(url.pathname);

/** One copy of each file: the old version goes, whatever stands behind the "?". */
async function keep(url, answer) {
  const kept = await caches.open(KEPT); await kept.delete(url.pathname, {ignoreSearch: true}); await kept.put(url.pathname + url.search, answer);
}

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("message", e => {                                  // on the first visit the page had its files before this script ran
  e.waitUntil(Promise.all((e.data.loaded || []).map(async v => {
    const url = new URL(v); if (!mine(url)) return;
    const answer = await fetch(url.pathname + url.search, {cache: "force-cache"}); if (answer.ok) await keep(url, answer);
  })).catch(() => {}));
});
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url); if (e.request.method !== "GET" || !mine(url)) return;
  e.respondWith(fetch(e.request).then(answer => {
    if (answer.ok) e.waitUntil(keep(url, answer.clone()));
    return answer;
  }, async error => {
    const old = await (await caches.open(KEPT)).match(url.pathname, {ignoreSearch: true}); if (old) return old;
    throw error;
  }));
});
