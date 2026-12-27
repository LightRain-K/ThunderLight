var CACHE_NAME = 'thunderlight-v5';
var CORE_ASSETS = [
  '/',
  '/messenger.html',
  '/download/',
  '/status.html',
  '/tools/',
  '/tools/tools.css',
  '/tools/tools.js',
  '/tools/vendor/qrcode-generator.js',
  '/tools/image.html',
  '/tools/pdf.html',
  '/tools/units.html',
  '/tools/drone-calc.html',
  '/tools/resistor.html',
  '/tools/password.html',
  '/tools/json.html',
  '/tools/qr.html'
];

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME).then(function (cache) {
      return cache.addAll(CORE_ASSETS).catch(function () { /* ignore individual failures */ });
    }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (key) { return key !== CACHE_NAME; })
        .map(function (key) { return caches.delete(key); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (event) {
  var request = event.request;
  if (request.method !== 'GET') return;
  var url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  event.respondWith(
    fetch(request).then(function (response) {
      if (response && response.status === 200) {
        var copy = response.clone();
        caches.open(CACHE_NAME).then(function (cache) { cache.put(request, copy); });
      }
      return response;
    }).catch(function () {
      return caches.match(request);
    })
  );
});
