// Acesso: senha uma vez por aparelho; Face ID/Touch ID opcional (passkey). Com biometria ligada, cada abertura do app
// pede a biometria (a sessão deixa de ficar salva) e voltar depois de 5 min em segundo plano também pede.
import { api, requireLogin } from "./api.js";
import { getState } from "./store.js";

const FACEID_KEY = "financi-faceid"; // id da passkey deste aparelho (biometria ligada aqui)
const UNLOCKED_KEY = "financi-unlocked"; // sessionStorage: já desbloqueado nesta abertura do app

export function store(area, k, v) {
  try {
    const st = area === "s" ? sessionStorage : localStorage;
    if (v === undefined) return st.getItem(k);
    if (v === null) st.removeItem(k);
    else st.setItem(k, v);
  } catch { /* navegação privada */ }
  return null;
}
export const hasFaceId = () => !!store("l", FACEID_KEY) && !!window.PublicKeyCredential;
export const faceIdKey = () => store("l", FACEID_KEY);
export const markUnlocked = () => store("s", UNLOCKED_KEY, "1");
export const BIO_NAME = /iPhone|iPad/.test(navigator.userAgent) ? "Face ID" : /Mac/.test(navigator.userAgent) ? "Touch ID" : "biometria";

const b64u = {
  enc: (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""),
  dec: (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), (c) => c.charCodeAt(0)),
};
// credencial do navegador → JSON que o servidor confere (py_webauthn)
function credJSON(c) {
  const r = c.response;
  const out = { id: c.id, rawId: b64u.enc(c.rawId), type: c.type, clientExtensionResults: {}, response: { clientDataJSON: b64u.enc(r.clientDataJSON) } };
  if (c.authenticatorAttachment) out.authenticatorAttachment = c.authenticatorAttachment;
  if (r.attestationObject) {
    out.response.attestationObject = b64u.enc(r.attestationObject);
    out.response.transports = r.getTransports ? r.getTransports() : [];
  } else {
    out.response.authenticatorData = b64u.enc(r.authenticatorData);
    out.response.signature = b64u.enc(r.signature);
    if (r.userHandle) out.response.userHandle = b64u.enc(r.userHandle);
  }
  return out;
}
const postJSON = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });

/** Entra com a senha. Com biometria ligada a senha não fica salva (a próxima abertura pede a biometria). */
export async function passwordLogin(password) {
  const r = await postJSON("/api/auth/login", { password, remember: !hasFaceId() }).catch(() => null);
  if (r && r.ok) return { ok: true };
  return { ok: false, message: r && r.status === 401 ? "Senha incorreta" : "Sem conexão. Tente de novo." };
}

let bioBusy = false;
export async function bioLogin() {
  if (bioBusy) return { ok: false };
  bioBusy = true;
  try {
    const opts = await (await fetch("/api/auth/passkey/login/options", { method: "POST" })).json();
    const cred = await navigator.credentials.get({ publicKey: { ...opts, challenge: b64u.dec(opts.challenge),
      allowCredentials: (opts.allowCredentials || []).map((c) => ({ ...c, id: b64u.dec(c.id) })) } });
    const r = await postJSON("/api/auth/passkey/login", { credential: credJSON(cred) });
    if (r.ok) return { ok: true };
    const j = await r.json().catch(() => ({}));
    return { ok: false, message: j.detail || "Não foi possível confirmar. Use a senha." };
  } catch (e) {
    // cancelado pela pessoa (ou o navegador pediu um toque antes): fica a tela com o botão e a senha
    return { ok: false, message: ["NotAllowedError", "AbortError"].includes(e.name) ? "" : `${BIO_NAME} indisponível agora. Use a senha.` };
  } finally {
    bioBusy = false;
  }
}

export async function bioSupported() {
  try { return !!window.PublicKeyCredential && await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable(); } catch { return false; }
}

const deviceLabel = () => {
  const ua = navigator.userAgent;
  return /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? "Android" : /Mac/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows" : "Aparelho";
};

/** Liga a biometria neste aparelho. Devolve a mensagem para o aviso. */
export async function enableFaceId() {
  try {
    const opts = await api.post("/api/auth/passkey/register/options");
    const cred = await navigator.credentials.create({ publicKey: { ...opts, challenge: b64u.dec(opts.challenge),
      user: { ...opts.user, id: b64u.dec(opts.user.id) },
      excludeCredentials: (opts.excludeCredentials || []).map((c) => ({ ...c, id: b64u.dec(c.id) })) } });
    const r = await api.post("/api/auth/passkey/register", { credential: credJSON(cred), label: deviceLabel() });
    store("l", FACEID_KEY, String(r.id));
    markUnlocked();
    return `Pronto: o Financi vai abrir com ${BIO_NAME}`;
  } catch (e) {
    if (e.name === "InvalidStateError") { store("l", FACEID_KEY, "1"); return `Este aparelho já tem ${BIO_NAME} ligado`; }
    if (e.name === "NotAllowedError" || e.name === "AbortError" || e.status) return null;
    return `Não foi possível ligar: ${e.message}`;
  }
}

export async function disableFaceId() {
  const id = store("l", FACEID_KEY);
  if (id && /^\d+$/.test(id)) await api.del(`/api/auth/passkeys/${id}`).catch(() => null);
  store("l", FACEID_KEY, null);
  await api.post("/api/auth/session", { remember: true }); // volta a ficar salvo neste aparelho
}

export function forgetDevice(id) {
  if (String(id) === store("l", FACEID_KEY)) store("l", FACEID_KEY, null);
}

export async function logout() {
  await fetch("/api/auth/logout", { method: "POST" });
  store("l", FACEID_KEY, null);
  store("s", UNLOCKED_KEY, null);
  location.reload();
}

/** Na abertura: com biometria ligada, cada abertura do app pede a biometria (recarregar na mesma abertura não pede). */
export async function onStart() {
  if (hasFaceId() && !store("s", UNLOCKED_KEY)) await fetch("/api/auth/logout", { method: "POST" }).catch(() => null);
  let hiddenAt = 0;
  document.addEventListener("visibilitychange", async () => {
    if (document.hidden) { hiddenAt = Date.now(); return; }
    if (!hasFaceId() || !getState().status?.auth || !hiddenAt || Date.now() - hiddenAt < 5 * 60e3) return;
    hiddenAt = 0;
    await fetch("/api/auth/logout", { method: "POST" });
    store("s", UNLOCKED_KEY, null);
    await requireLogin();
  });
}
