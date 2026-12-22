// Only shows reminders and answers clicks on them. It stores nothing and never touches the pages' requests.
addEventListener('install', () => skipWaiting());
addEventListener('notificationclick', (e) => {
  const { url, link } = e.notification.data || {};
  e.notification.close();
  if (e.action === 'join' && link) return e.waitUntil(clients.openWindow(link));
  e.waitUntil(clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (ws) => {
    const w = ws.find((x) => x.visibilityState === 'visible') || ws[0];
    if (!w) return clients.openWindow(url);
    await w.focus(); w.postMessage({ go: url });
  }));
});
