// Recebe as notificações de queda de preço, mesmo com o site fechado.
self.addEventListener('push', e => {
  const d = e.data ? e.data.json() : {};
  e.waitUntil(self.registration.showNotification(d.title || 'Preços do Beltrame', {
    body: d.body || '', icon: 'icon-192.png', tag: 'precos', renotify: true, data: {hash: d.hash || ''},
  }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = self.registration.scope + e.notification.data.hash;
  e.waitUntil((async () => {
    const tabs = await self.clients.matchAll({type: 'window'});
    if (!tabs.length) return self.clients.openWindow(url);
    await tabs[0].focus();
    tabs[0].postMessage({hash: e.notification.data.hash});
  })());
});
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
