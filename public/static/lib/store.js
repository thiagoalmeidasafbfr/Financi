// Estado global pequeno: dados de apoio (pessoas, contas, categorias), filtro por pessoa, folhas abertas e aviso.
// As telas leem com useStore() e buscam os próprios dados com useData(url); depois de qualquer gravação,
// changed() faz todas as telas abertas buscarem de novo.
import { useEffect, useState } from "../vendor/preact-htm.js";
import { api } from "./api.js";

const PERSON_KEY = "financi-pessoa";
const read = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const write = (k, v) => { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* navegação privada */ } };

const state = {
  ready: false,
  status: null,
  people: [],
  accounts: [],
  categories: [],
  profile: null,
  person: read(PERSON_KEY) || "all",
  version: 0,
  sheets: [],
  toast: null,
  lock: null,
};
const subs = new Set();

export const getState = () => state;
export function set(patch) {
  Object.assign(state, patch);
  subs.forEach((f) => f());
}
export function useStore() {
  const [, force] = useState(0);
  useEffect(() => {
    const f = () => force((n) => n + 1);
    subs.add(f);
    return () => subs.delete(f);
  }, []);
  return state;
}

export async function loadBase() {
  const [status, people, accounts, categories, profile] = await Promise.all([
    api.get("/api/status"), api.get("/api/people"), api.get("/api/accounts"), api.get("/api/categories"), api.get("/api/profile"),
  ]);
  const valid = state.person === "all" || state.person === "conjunto" || people.some((p) => String(p.id) === state.person);
  set({ status, people, accounts, categories, profile, ready: true, person: valid ? state.person : "all" });
}

/** Depois de gravar: atualiza os dados de apoio e faz as telas abertas buscarem de novo. */
export function changed() {
  set({ version: state.version + 1 });
  loadBase().catch(() => null);
}

export function setPerson(person) {
  write(PERSON_KEY, person === "all" ? null : person);
  set({ person, version: state.version + 1 });
}

/** Acrescenta ?person= quando há filtro por pessoa. */
export function withPerson(url, person = state.person) {
  if (!person || person === "all") return url;
  return `${url}${url.includes("?") ? "&" : "?"}person=${encodeURIComponent(person)}`;
}

/** Busca os dados da tela; refaz quando a URL muda ou depois de uma gravação. Mantém o anterior enquanto carrega. */
export function useData(url) {
  const { version } = useStore();
  const [result, setResult] = useState({ data: null, error: null, url: null });
  useEffect(() => {
    if (!url) return undefined;
    let alive = true;
    api.get(url, { quiet: true })
      .then((data) => alive && setResult({ data, error: null, url }))
      .catch((error) => alive && setResult((r) => ({ ...r, error, url })));
    return () => { alive = false; };
  }, [url, version]);
  return { data: result.data, error: result.error, loading: result.url !== url };
}

// ------------------------------------------------------------ apoio às telas
export const liquidKinds = new Set(["corrente", "poupanca", "dinheiro"]);
export const accountName = (id) => state.accounts.find((a) => a.id === id)?.name ?? "";
export function categoryIndex() {
  const out = new Map();
  for (const c of state.categories) {
    out.set(c.id, { ...c, label: c.name });
    for (const k of c.children) out.set(k.id, { ...k, label: `${c.name} › ${k.name}`, parent: c });
  }
  return out;
}
export const personName = (id) => state.people.find((p) => p.id === id)?.name ?? "";

// ------------------------------------------------------------ aviso rápido
let toastTimer = null;
export function toast(message, action = null) {
  clearTimeout(toastTimer);
  set({ toast: { message, action } });
  toastTimer = setTimeout(() => set({ toast: null }), action ? 6000 : 3200);
}

// ------------------------------------------------------------ folhas (formulários por cima da tela)
let sheetId = 0;
/** Abre uma folha. render(close) devolve o conteúdo; a promessa resolve com o valor passado a close(). */
export function openSheet(render, opts = {}) {
  return new Promise((resolve) => {
    const id = ++sheetId;
    const close = (value) => {
      set({ sheets: state.sheets.filter((s) => s.id !== id) });
      resolve(value);
    };
    set({ sheets: [...state.sheets, { id, render, close, wide: !!opts.wide }] });
  });
}
export const closeTopSheet = () => state.sheets.at(-1)?.close(undefined);
export const closeAllSheets = () => state.sheets.slice().reverse().forEach((s) => s.close(undefined));
