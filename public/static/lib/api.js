// Chamadas à API: JSON na ida e na volta, mensagem de erro do servidor no aviso, e entrada (senha/Face ID)
// quando a sessão expira — o pedido é repetido depois de entrar.
import { set, toast } from "./store.js";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

let loginWait = null;
/** Mostra a tela de entrada; pedidos em paralelo esperam o mesmo login. */
export function requireLogin() {
  loginWait ||= new Promise((resolve) => set({ lock: resolve })).finally(() => { loginWait = null; });
  return loginWait;
}

export async function request(method, url, body, { quiet = false } = {}) {
  const opts = { method, headers: {}, credentials: "same-origin" };
  if (body instanceof FormData) opts.body = body;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let r;
  try {
    r = await fetch(url, opts);
  } catch {
    if (!quiet) toast("Sem conexão. Tente de novo.");
    throw new ApiError("Sem conexão", 0);
  }
  if (r.status === 401 && !url.startsWith("/api/auth/")) {
    await requireLogin();
    return request(method, url, body, { quiet });
  }
  if (!r.ok) {
    let detail = r.status >= 500 ? "Algo deu errado no servidor. Tente de novo." : "Não foi possível concluir";
    try {
      const j = await r.json();
      if (typeof j.detail === "string") detail = j.detail;
    } catch { /* sem corpo */ }
    if (!quiet) toast(detail);
    throw new ApiError(detail, r.status);
  }
  if (r.status === 204) return null;
  return (r.headers.get("content-type") || "").includes("json") ? r.json() : r;
}

export const api = {
  get: (url, o) => request("GET", url, undefined, o),
  post: (url, body, o) => request("POST", url, body ?? {}, o),
  put: (url, body, o) => request("PUT", url, body, o),
  del: (url, o) => request("DELETE", url, undefined, o),
};

/** Monta a query string sem os valores vazios. */
export function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== "" && v !== false) p.set(k, v);
  const s = p.toString();
  return s ? `?${s}` : "";
}
