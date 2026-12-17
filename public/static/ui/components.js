// Componentes reutilizáveis: ícones, valores, campos, seletores, listas, folhas, confirmações e avisos.
import { html, useEffect, useRef, useState } from "../vendor/preact-htm.js";
import * as f from "../lib/format.js";
import { categoryIndex, closeTopSheet, liquidKinds, openSheet, set, setPerson, useStore } from "../lib/store.js";

// ------------------------------------------------------------ ícones (traço, 24×24)
const PATHS = {
  home: "M4 11 12 4l8 7v9H4z M10 20v-5h4v5",
  list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  wallet: "M3 7a2 2 0 0 1 2-2h13v4 M3 7v11a2 2 0 0 0 2 2h15V9H5a2 2 0 0 1-2-2z M16 14.5h.01",
  card: "M3 6h18v13H3z M3 10h18 M7 15h3",
  target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10z M12 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2z",
  chart: "M4 20V10 M10 20V4 M16 20v-7 M21 20H3",
  settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3 1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8 1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z",
  plus: "M12 5v14M5 12h14",
  x: "M6 6l12 12M18 6 6 18",
  check: "M5 12.5l4.5 4.5L19 7.5",
  left: "M15 18l-6-6 6-6",
  right: "M9 18l6-6-6-6",
  down: "M6 9l6 6 6-6",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14z M20 20l-4-4",
  transfer: "M7 7h13l-4-4 M17 17H4l4 4",
  repeat: "M17 2l4 4-4 4 M3 11V9a3 3 0 0 1 3-3h15 M7 22l-4-4 4-4 M21 13v2a3 3 0 0 1-3 3H3",
  calendar: "M4 6h16v15H4z M4 10h16 M8 3v4 M16 3v4",
  upload: "M12 15V4 M7 9l5-5 5 5 M5 20h14",
  download: "M12 4v11 M7 10l5 5 5-5 M5 20h14",
  trash: "M4 7h16 M10 11v6 M14 11v6 M6 7l1 13h10l1-13 M9 7V4h6v3",
  edit: "M4 20h4L19 9l-4-4L4 16z M13.5 6.5l4 4",
  alert: "M12 9v4 M12 17h.01 M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 11v5 M12 8h.01",
  in: "M12 19V5 M5 12l7-7 7 7",
  out: "M12 5v14 M5 12l7 7 7-7",
  bank: "M3 10h18 M5 10v8 M9.5 10v8 M14.5 10v8 M19 10v8 M3 20h18 M12 3l9 5H3z",
  cash: "M3 6h18v12H3z M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M6 9v.01 M18 15v.01",
  piggy: "M5 11a7 6 0 0 1 13-2h2v4l-2 1a7 6 0 0 1-3 3v2h-3v-1.5a8 8 0 0 1-3 0V19H6v-2.5A6 6 0 0 1 5 11z M15 10h.01",
  loan: "M12 3v18 M17 6.5C17 5 15 4 12 4s-5 1-5 3.5S9.5 11 12 11.5s5 1.5 5 4-2 3.5-5 3.5-5-1-5-3",
  face: "M4 8V6a2 2 0 0 1 2-2h2 M16 4h2a2 2 0 0 1 2 2v2 M20 16v2a2 2 0 0 1-2 2h-2 M8 20H6a2 2 0 0 1-2-2v-2 M9 9.5v1 M15 9.5v1 M12 9.5v3.5h-1 M9.5 15.5c1.4 1.2 3.6 1.2 5 0",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  filter: "M3 5h18l-7 8v6l-4 2v-8z",
  sparkle: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 7v5l3 2",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4 21a8 8 0 0 1 16 0",
  tag: "M3 12V4h8l10 10-8 8z M7.5 8.5h.01",
  flag: "M5 21V4 M5 4h11l-2 4 2 4H5",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  eyeoff: "M3 3l18 18 M10.6 5.1A10 10 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3 3.9 M6.6 6.6C3.8 8.4 2 12 2 12s3.5 7 10 7a9.6 9.6 0 0 0 5.4-1.6 M9.9 9.9a3 3 0 0 0 4.2 4.2",
  grid: "M3 3h18v18H3z M3 9h18 M3 15h18 M9 3v18 M15 3v18",
  bell: "M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9 M10.3 21a1.9 1.9 0 0 0 3.4 0",
  book: "M4 19.5A2.5 2.5 0 0 1 6.5 17H20 M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z",
  mic: "M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z M19 10v2a7 7 0 0 1-14 0v-2 M12 19v3",
  camera: "M3 8a2 2 0 0 1 2-2h2l2-2h6l2 2h2a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  chat: "M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z",
  trophy: "M8 21h8 M12 17v4 M7 4h10v5a5 5 0 0 1-10 0z M17 5h3v2a3 3 0 0 1-3 3 M7 5H4v2a3 3 0 0 0 3 3",
  send: "M22 2 11 13 M22 2l-7 20-4-9-9-4z",
  pause: "M8 5v14 M16 5v14",
  play: "M7 4l13 8-13 8z",
  archive: "M3 4h18v4H3z M5 8v12h14V8 M10 12h4",
};
export const Icon = ({ name, size }) => html`<svg class="i" viewBox="0 0 24 24" aria-hidden="true" style=${size ? `width:${size}px;height:${size}px` : ""}>
  ${(PATHS[name] || "").split(" M").map((d, i) => html`<path d=${i ? `M${d}` : d} />`)}
</svg>`;

export const KIND_ICON = { corrente: "bank", poupanca: "piggy", dinheiro: "cash", investimento: "chart", cartao: "card" };

// ------------------------------------------------------------ valores
export const Money = ({ value, cls = "" }) => html`<span class=${`money ${cls}`}>${f.money(value)}</span>`;
/** Valor de lançamento: entrada em verde com +, saída com −. */
export const Amount = ({ value, kind }) => {
  const v = Number(value);
  const cls = kind === "transferencia" ? "muted" : v > 0 ? "pos" : "";
  return html`<span class=${`money ${cls}`}>${f.signed(v)}</span>`;
};
export const Badge = ({ tone = "", children }) => html`<span class=${`badge ${tone}`}>${children}</span>`;
/** Atrasado em laranja (calmo); vermelho fica só para gasto acima do limite. */
export const StatusBadge = ({ status }) => (status === "atrasado"
  ? html`<${Badge} tone="warn">atrasado<//>` : status === "pendente" ? html`<${Badge} tone="accent">pendente<//>` : null);
/** Tom pelo quanto já foi usado: laranja a partir de 75%, coral acima de 100%. */
export const usageTone = (value, max) => (max > 0 && value > max ? "neg" : max > 0 && value / max >= 0.75 ? "warn" : "");
export const Progress = ({ value, max, tone, mark }) => {
  const p = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  const t = tone ?? usageTone(value, max);
  return html`<div class=${`bar ${t}`} role="progressbar" aria-valuenow=${Math.round(p)} aria-valuemin="0" aria-valuemax="100">
    <span style=${`width:${p}%`}></span>${mark !== undefined && mark !== null ? html`<i class="mark" style=${`left:${Math.min(100, mark * 100)}%`}></i>` : null}</div>`;
};
/** Anel de progresso (metas): roxo, verde-limão quando completa. */
export const Ring = ({ value, max, size = 56, stroke = 6, label }) => {
  const p = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  return html`<span class=${`ring ${p >= 1 ? "done" : ""}`} style=${`width:${size}px;height:${size}px`} role="img" aria-label=${`${Math.round(p * 100)}%`}>
    <svg width=${size} height=${size} viewBox=${`0 0 ${size} ${size}`}>
      <circle class="track" cx=${size / 2} cy=${size / 2} r=${r} stroke-width=${stroke} />
      <circle class="value" cx=${size / 2} cy=${size / 2} r=${r} stroke-width=${stroke} stroke-dasharray=${`${c * p} ${c}`} />
    </svg><span class="label" style=${size < 64 ? "font-size:14px" : ""}>${label ?? `${Math.round(p * 100)}%`}</span></span>`;
};
/** Medidor em meia-lua (limite do mês). */
export const Gauge = ({ value, max, caption, width = 240 }) => {
  const p = max > 0 ? Math.max(0, value / max) : 0;
  const stroke = 18;
  const r = (width - stroke) / 2;
  const len = Math.PI * r;
  const h = r + stroke / 2;
  return html`<div class=${`gauge ${usageTone(value, max)}`} role="img" aria-label=${`${Math.round(p * 100)}% do limite`}>
    <svg width=${width} height=${h} viewBox=${`0 0 ${width} ${h}`}>
      <path class="track" d=${`M ${stroke / 2} ${h} A ${r} ${r} 0 0 1 ${width - stroke / 2} ${h}`} stroke-width=${stroke} />
      ${p > 0 ? html`<path class="value" d=${`M ${stroke / 2} ${h} A ${r} ${r} 0 0 1 ${width - stroke / 2} ${h}`} stroke-width=${stroke}
        stroke-dasharray=${`${len * Math.min(1, p)} ${len}`} />` : null}
    </svg>
    <span class="pct">${f.pct(p)}</span>${caption ? html`<span class="cap">${caption}</span>` : null}</div>`;
};
export const Kpi = ({ label, value, sub, big, tone }) => html`<div class=${`kpi ${big ? "big" : ""}`}>
  <span class="label">${label}</span><span class=${`value money ${tone || ""}`}>${typeof value === "number" ? f.money(value) : value}</span>
  ${sub ? html`<span class="sub">${sub}</span>` : null}</div>`;
/** Variação contra o período anterior: melhora em verde, piora em laranja (sem alarme). */
export const Delta = ({ now, before, inverse = false }) => {
  const d = f.delta(now, before);
  if (d === null || !isFinite(d) || Math.abs(d) < 0.005) return html`<span class="muted small">igual</span>`;
  const good = inverse ? d < 0 : d > 0;
  return html`<span class=${`small ${good ? "pos" : "warn"}`}>${d > 0 ? "▲" : "▼"} ${f.pct(Math.abs(d))}</span>`;
};

/** Aviso de orçamento: a categoria passou de 75% do limite (ou estourou). */
export function BudgetAlert({ a, onDismiss, here }) {
  return html`<div class=${`alert nudge budget-alert ${a.over ? "neg" : ""}`}>
    <span class="ic"><${Icon} name="alert" /></span>
    <div class="body">
      <b>${a.over ? `${a.name}: ${f.money(-a.left)} acima do limite` : `${a.name}: ${f.pct(a.pct)} do limite usado`}</b>
      <span class="small muted">${a.over ? `Gasto ${f.money(a.spent)} de ${f.money(a.limit)} neste mês.`
        : a.days_left ? `Restam ${f.money(a.left)} para ${f.plural(a.days_left, "dia", "dias")}.` : `Restam ${f.money(a.left)}.`}</span>
      ${here && !onDismiss ? null : html`<div class="actions">${here ? null : html`<a class="btn sm primary" href="#/planejamento/orcamento">Ver orçamento</a>`}
        ${onDismiss ? html`<button class="btn sm ghost" onClick=${onDismiss}>Dispensar</button>` : null}</div>`}
    </div>
  </div>`;
}

// ------------------------------------------------------------ estados
export const Loading = () => html`<div class="loading"><div class="spinner"></div></div>`;
export const Empty = ({ icon = "info", title, children }) => html`<div class="empty">
  ${title ? html`<span class="glyph"><${Icon} name=${icon} /></span><b>${title}</b>` : html`<${Icon} name=${icon} />`}<div class="small">${children}</div></div>`;
export const ErrorBox = ({ error }) => html`<div class="alert neg"><${Icon} name="alert" /><span class="grow">${error?.message || "Não foi possível carregar"}</span></div>`;

// ------------------------------------------------------------ controles
export const Seg = ({ value, options, onChange, full }) => html`<div class=${`seg ${full ? "full" : ""}`} role="tablist">
  ${options.map(([v, label]) => html`<button type="button" role="tab" aria-selected=${v === value} class=${v === value ? "on" : ""}
    onClick=${() => onChange(v)}>${label}</button>`)}</div>`;
export const Tabs = ({ items, current }) => html`<nav class="tabs">${items.map(([href, label]) =>
  html`<a href=${href} class=${current === href ? "on" : ""}>${label}</a>`)}</nav>`;
export const MonthNav = ({ month, onChange }) => html`<div class="month-nav">
  <button class="icon-btn" aria-label="Mês anterior" onClick=${() => onChange(f.addMonths(month, -1))}><${Icon} name="left" /></button>
  <button class="label" title="Voltar ao mês atual" onClick=${() => onChange(f.monthStart(f.today()))}>${f.monthLabel(month)}</button>
  <button class="icon-btn" aria-label="Próximo mês" onClick=${() => onChange(f.addMonths(month, 1))}><${Icon} name="right" /></button>
</div>`;

export const Field = ({ label, hint, children }) => html`<label class="field"><span>${label}</span>${children}${hint ? html`<small class="hint">${hint}</small>` : null}</label>`;

/** Campo de valor em reais: aceita "1.234,56" e devolve número (ou null). */
export function MoneyInput({ value, onInput, big, autofocus, placeholder = "0,00", ...rest }) {
  const ref = useRef(null);
  const [text, setText] = useState(f.moneyInput(value));
  useEffect(() => { if (f.parseMoney(text) !== value) setText(f.moneyInput(value)); }, [value]);
  useEffect(() => { if (autofocus) setTimeout(() => ref.current?.focus(), 80); }, []);
  return html`<input ref=${ref} type="text" inputmode="decimal" autocomplete="off" class=${big ? "amount-input" : ""} placeholder=${placeholder}
    value=${text} onInput=${(e) => { setText(e.target.value); onInput(f.parseMoney(e.target.value)); }} ...${rest} />`;
}

export const Switch = ({ checked, onChange, label, hint }) => html`<label class="check">
  <input type="checkbox" class="switch" checked=${checked} onChange=${(e) => onChange(e.target.checked)} />
  <span class="grow">${label}${hint ? html`<br /><small class="muted">${hint}</small>` : null}</span></label>`;

/** Seleção de conta. which: "all" | "liquid" | "noncard" | "pay" (de onde sai um pagamento). */
export function AccountSelect({ value, onChange, which = "all", empty, exclude }) {
  const { accounts } = useStore();
  const list = accounts.filter((a) => a.id !== exclude && (which === "all" || (which === "liquid" || which === "pay"
    ? liquidKinds.has(a.kind) : which === "noncard" ? a.kind !== "cartao" : which === "card" ? a.kind === "cartao" : true)));
  const groups = [["Contas", list.filter((a) => a.kind !== "cartao")], ["Cartões", list.filter((a) => a.kind === "cartao")]];
  return html`<select value=${value ?? ""} onChange=${(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
    ${empty !== undefined ? html`<option value="">${empty}</option>` : null}
    ${groups.filter(([, l]) => l.length).map(([g, l]) => html`<optgroup label=${g}>${l.map((a) => html`<option value=${a.id}>${a.name}</option>`)}</optgroup>`)}
  </select>`;
}

/** Seleção de categoria (principal e subcategorias) do tipo pedido. */
export function CategorySelect({ value, onChange, kind, empty = "Sem categoria", onlyTop }) {
  const { categories } = useStore();
  const list = categories.filter((c) => (!kind || c.kind === kind) && (c.active || c.id === value));
  return html`<select value=${value ?? ""} onChange=${(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
    ${empty !== null ? html`<option value="">${empty}</option>` : null}
    ${list.map((c) => (onlyTop || !c.children.length ? html`<option value=${c.id}>${c.name}</option>`
      : html`<optgroup label=${c.name}><option value=${c.id}>${c.name} (geral)</option>
        ${c.children.filter((k) => k.active || k.id === value).map((k) => html`<option value=${k.id}>${k.name}</option>`)}</optgroup>`))}
  </select>`;
}
export const categoryLabel = (id) => (id ? categoryIndex().get(id)?.label ?? "" : "Sem categoria");

export function PersonSelect({ cls = "input sm" }) {
  const { people, person } = useStore();
  if (!people.length) return null;
  return html`<select class=${cls} aria-label="De quem" value=${person} onChange=${(e) => setPerson(e.target.value)}>
    <option value="all">Todos</option>${people.map((p) => html`<option value=${String(p.id)}>${p.name}</option>`)}<option value="conjunto">Conjunto</option>
  </select>`;
}

// ------------------------------------------------------------ listas
export const Item = ({ icon, tone, title, desc, end, endSub, onClick, href, children }) => {
  const inner = html`${icon ? html`<span class=${`dot ${tone || ""}`}>${typeof icon === "string" ? html`<${Icon} name=${icon} />` : icon}</span>` : null}
    <span class="main"><span class="title">${title}</span>${desc ? html`<span class="desc">${desc}</span>` : null}</span>
    ${end !== undefined || endSub ? html`<span class="end">${end}${endSub ? html`<span class="xs muted">${endSub}</span>` : null}</span>` : null}${children}`;
  if (href) return html`<a class="item" href=${href} onClick=${onClick}>${inner}</a>`;
  if (onClick) return html`<button type="button" class="item" onClick=${onClick}>${inner}</button>`;
  return html`<div class="item">${inner}</div>`;
};

// ------------------------------------------------------------ folhas, confirmações e avisos
export function SheetHost() {
  const { sheets } = useStore();
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") closeTopSheet(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => { document.body.style.overflow = sheets.length ? "hidden" : ""; }, [sheets.length]);
  return sheets.map((s) => html`<div key=${s.id}><div class="backdrop" onClick=${() => s.close(undefined)}></div>
    <div class=${`sheet ${s.wide ? "wide" : ""}`} role="dialog" aria-modal="true">${s.render(s.close)}</div></div>`);
}
/** Cabeçalho, corpo e rodapé padrão de uma folha. */
export const Sheet = ({ title, close, children, foot }) => html`
  <div class="sheet-head"><h2>${title}</h2><button class="icon-btn" aria-label="Fechar" onClick=${() => close(undefined)}><${Icon} name="x" /></button></div>
  <div class="sheet-body">${children}</div>${foot ? html`<div class="sheet-foot">${foot}</div>` : null}`;

/** Pergunta de confirmação; resolve true/false. */
export const confirm = ({ title, message, ok = "Confirmar", danger = false }) => openSheet((close) => html`<${Sheet} title=${title} close=${close}
  foot=${html`<button class="btn" onClick=${() => close(false)}>Cancelar</button>
    <button class=${`btn ${danger ? "danger" : "primary"}`} onClick=${() => close(true)} autofocus>${ok}</button>`}>
  <p class="muted">${message}</p><//>`).then(Boolean);

/** Pergunta o alcance de uma mudança em recorrência/parcelamento: "one" | "next" | "all" | undefined. */
export const chooseScope = ({ action = "alterar", seriesKind }) => {
  const what = seriesKind === "parcelado" ? "parcelas" : seriesKind === "emprestimo" ? "parcelas" : "ocorrências";
  return openSheet((close) => html`<${Sheet} title=${action === "excluir" ? "Excluir de uma série" : "Alterar uma série"} close=${close}>
    <p class="muted" style="margin-bottom:16px">Este lançamento faz parte de ${seriesKind === "parcelado" ? "um parcelamento" : seriesKind === "emprestimo" ? "um empréstimo" : "uma recorrência"}. O que ${action}?</p>
    <div class="list">
      <${Item} icon="check" title="Só este" desc="Os outros ficam como estão" onClick=${() => close("one")} />
      <${Item} icon="right" title=${`Este e os próximos`} desc=${`As ${what} anteriores ficam como estão`} onClick=${() => close("next")} />
      <${Item} icon="repeat" title=${`Todos`} desc=${action === "excluir" ? `Apaga todas as ${what}, inclusive as pagas` : `Pagas só mudam descrição, categoria e observação`} onClick=${() => close("all")} />
    </div><//>`);
};

export function ToastHost() {
  const { toast } = useStore();
  if (!toast) return null;
  return html`<div class="toast" role="status"><span>${toast.message}</span>
    ${toast.action ? html`<button onClick=${() => { set({ toast: null }); toast.action.run(); }}>${toast.action.label}</button>` : null}</div>`;
}

/** Botão que fica desabilitado enquanto a ação roda (evita gravar duas vezes). */
export function AsyncButton({ onClick, children, cls = "btn", disabled = false, ...rest }) {
  const [busy, setBusy] = useState(false);
  const run = async (e) => {
    if (busy || disabled) return;
    setBusy(true);
    try { await onClick(e); } catch { /* o aviso já apareceu */ } finally { setBusy(false); }
  };
  return html`<button type="button" class=${cls} disabled=${busy || disabled} onClick=${run} ...${rest}>${children}</button>`;
}
