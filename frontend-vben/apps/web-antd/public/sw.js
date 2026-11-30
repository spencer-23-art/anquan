// Retire the legacy React worker at its existing registration URL.
self.addEventListener('install', (event) => {
  event.waitUntil(self.skipWaiting());
});
