/* نظام الأحوال — Service Worker: تخزين ملفات الواجهة للتحميل السريع */
const CACHE = "ahwal-shell-v1";
const SHELL = ["/", "/static/style.css", "/static/app.js", "/static/manifest.json", "/static/icon-192.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  // طلبات الـ API دائمًا من الشبكة (بيانات حية)
  if (url.pathname.startsWith("/api/")) return;
  // ملفات الواجهة: الشبكة أولًا مع الرجوع للنسخة المخزنة عند الانقطاع
  e.respondWith(
    fetch(e.request)
      .then((res) => {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(e.request, copy));
        return res;
      })
      .catch(() => caches.match(e.request))
  );
});
