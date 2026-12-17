// Tela de entrada: aparece quando a API pede login. Senha (salva no aparelho) ou Face ID/Touch ID.
import { html, useEffect, useRef, useState } from "../vendor/preact-htm.js";
import { BIO_NAME, bioLogin, hasFaceId, markUnlocked, passwordLogin } from "../lib/auth.js";
import { changed, getState, set, useStore } from "../lib/store.js";
import { Icon } from "../ui/components.js";

export function Lock() {
  const { lock } = useStore();
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const pw = useRef(null);
  const bio = hasFaceId();
  const finish = () => {
    markUnlocked();
    const done = getState().lock;
    set({ lock: null });
    done?.();
    changed();
  };
  useEffect(() => {
    if (!lock) return;
    setMsg("");
    if (bio) bioLogin().then((r) => (r.ok ? finish() : setMsg(r.message || ""))); // pede a biometria direto
    else setTimeout(() => pw.current?.focus(), 60);
  }, [!!lock]);
  if (!lock) return null;
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    const r = await passwordLogin(pw.current.value);
    setBusy(false);
    if (r.ok) { pw.current.value = ""; return finish(); }
    setMsg(r.message);
    pw.current.select();
  };
  return html`<div class="lock"><div class="lock-card">
    <div class="brand">Financi<span>.</span></div>
    <p class="muted">Suas finanças, num lugar só.</p>
    ${bio ? html`<button class="btn block" onClick=${async () => { const r = await bioLogin(); r.ok ? finish() : setMsg(r.message || ""); }}>
      <${Icon} name="face" />Entrar com ${BIO_NAME}</button>` : null}
    <form class="form" onSubmit=${submit} autocomplete="on">
      <input type="text" name="username" autocomplete="username" value="financi" hidden />
      <input ref=${pw} class="input" type="password" name="password" placeholder="Senha" autocomplete="current-password" aria-label="Senha" required />
      <button type="submit" class="btn primary block" disabled=${busy}>Entrar</button>
    </form>
    <p class="lock-msg" role="alert">${msg}</p>
  </div></div>`;
}
