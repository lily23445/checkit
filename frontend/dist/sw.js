// Minimal service worker: makes the check-in page installable. Offline queue lives in the page (localStorage).
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', () => {});
