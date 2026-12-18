// Financi: guarda a casca do app (página, estilos, módulos) no aparelho para abrir na hora, sem esperar o servidor
// acordar. Os dados (/api) sempre vêm da rede. A cada abertura a casca é conferida em segundo plano; se mudou,
// o cache é atualizado e o app mostra "Nova versão" (vale a partir da próxima abertura ou ao tocar em Atualizar).
const CACHE = "financi-shell-v8";
const CODE = ["/", "/static/app.js", "/static/fonts/fonts.css", "/static/styles/tokens.css", "/static/styles/app.css", "/static/vendor/preact-htm.js",
  "/static/lib/api.js", "/static/lib/auth.js", "/static/lib/format.js", "/static/lib/lessons.js", "/static/lib/router.js", "/static/lib/spoken.js", "/static/lib/store.js",
  "/static/ui/components.js", "/static/ui/bell.js", "/static/ui/charts.js", "/static/ui/lessonhint.js", "/static/ui/txlist.js", "/static/ui/voice.js",
  "/static/pages/accounts.js", "/static/pages/assistant.js", "/static/pages/cards.js", "/static/pages/entry.js", "/static/pages/home.js",
  "/static/pages/insights.js", "/static/pages/learn.js", "/static/pages/loans.js", "/static/pages/sheetio.js", "/static/pages/gridgroups.js",
  "/static/pages/login.js", "/static/pages/monthgrid.js", "/static/pages/planning.js", "/static/pages/reports.js", "/static/pages/settings.js", "/static/pages/transactions.js"];
const FONTS = ["khand-500", "khand-600", "khand-700", "hind-400", "hind-500", "hind-600"]
  .flatMap((f) => [`/static/fonts/${f}-latin.woff2`, `/static/fonts/${f}-latin-ext.woff2`]);
const SHELL = [...CODE, ...FONTS, "/static/manifest.webmanifest", "/static/icons/icon-192.png"];
const WATCH = new Set(CODE); // mudança nestes avisa a página

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL.map((u) => new Request(u, { cache: "no-cache" })))).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// compara o conteúdo (não o ETag: no Vercel a página vem da função, e o ETag pode variar entre instâncias)
const changed = async (a, b) => (await a.clone().text()) !== (await b.clone().text());

let notified = false;
async function notifyUpdated() {
  if (notified) return;
  notified = true;
  const clients = await self.clients.matchAll({ type: "window" });
  clients.forEach((c) => c.postMessage({ type: "updated" }));
  setTimeout(() => { notified = false; }, 10000);
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  const nav = req.mode === "navigate";
  if (!nav && !url.pathname.startsWith("/static/")) return; // /api e /sw.js: sempre da rede
  const key = nav ? "/" : url.pathname;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const cached = await cache.match(key);
    const before = cached && WATCH.has(key) ? cached.clone() : null; // a página consome o corpo de `cached`
    const update = fetch(nav ? "/" : req, { cache: "no-cache" }).then(async (res) => {
      if (res.ok && res.type === "basic") {
        const isNew = before && await changed(before, res);
        await cache.put(key, res.clone());
        if (isNew) await notifyUpdated();
      }
      return res;
    });
    if (cached) {
      e.waitUntil(update.catch(() => null));
      return cached;
    }
    return update;
  })());
});
