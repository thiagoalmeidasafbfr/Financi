// Rotas pelo endereço depois do # (ex.: #/contas/cartoes/5?fatura=12): funciona sem servidor de rotas e no app instalado.
import { useEffect, useState } from "../vendor/preact-htm.js";

export function parseHash(hash = location.hash) {
  const raw = hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  const parts = path.split("/").filter(Boolean);
  return { path: `/${parts.join("/")}`, parts, query: Object.fromEntries(new URLSearchParams(query)) };
}

export function useRoute() {
  const [route, setRoute] = useState(parseHash());
  useEffect(() => {
    const on = () => setRoute(parseHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

export function href(path, query = {}) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== null && v !== undefined && v !== "" && v !== false) p.set(k, v);
  const s = p.toString();
  return `#${path}${s ? `?${s}` : ""}`;
}

/** Vai para outra tela (push) ou troca só os filtros da atual (replace, sem encher o histórico). */
export function go(path, query = {}, { replace = false } = {}) {
  const target = href(path, query);
  if (replace) location.replace(target);
  else location.hash = target;
}
