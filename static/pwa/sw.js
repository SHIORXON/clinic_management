// Service worker: faqat statik fayllarni tezlashtiradi. API so'rovlari va HTML sahifa HECH QACHON keshlanmaydi
// (HTML ichida foydalanuvchi holati va CSRF bor), shuning uchun eski ma'lumot ko'rinib qolmaydi.
const CACHE = "goldmed-static-v2";
const OFFLINE = "/offline/";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.add(OFFLINE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (req.mode === "navigate") {
    e.respondWith(fetch(req).catch(() => caches.match(OFFLINE)));
    return;
  }
  if (url.pathname.startsWith("/static/dist/")) {
    // Dastur kodi (app.js, app.css): AVVAL SERVERDAN so'raydi (o'zgargan bo'lsa darhol yangisi chiqadi),
    // internet bo'lmasa keshdan beradi.
    e.respondWith(
      caches.open(CACHE).then(async (cache) => {
        try {
          const res = await fetch(req, { cache: "no-cache" });
          if (res.ok) cache.put(req, res.clone());
          return res;
        } catch (err) {
          const hit = await cache.match(req);
          if (hit) return hit;
          throw err;
        }
      })
    );
    return;
  }
  if (url.pathname.startsWith("/static/")) {
    // keshdan darhol beradi, fonda yangilaydi
    e.respondWith(
      caches.open(CACHE).then(async (cache) => {
        const hit = await cache.match(req);
        const net = fetch(req).then((res) => { if (res.ok) cache.put(req, res.clone()); return res; }).catch(() => hit);
        return hit || net;
      })
    );
  }
});
