// DermaScan Pass-Through Service Worker (v3)
// Keeps the app 100% installable as a standalone Web App / WebAPK / Play TWA
// while clearing legacy caches and always fetching fresh network responses
// (zero stale index.html or API data).

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
      .catch(() => {})
  );
});

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') {
    return;
  }
  event.respondWith(fetch(event.request));
});
