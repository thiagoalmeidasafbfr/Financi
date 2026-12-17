// Lançamentos: o extrato com filtros (período, tipo, situação, conta, categoria, busca), totais, revisão e exportação.
import { html, useEffect, useState } from "../vendor/preact-htm.js";
import { api, qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { go, href } from "../lib/router.js";
import { changed, getState, openSheet, toast, useData, useStore, withPerson } from "../lib/store.js";
import {
  AccountSelect, AsyncButton, Empty, ErrorBox, Field, Icon, Item, Loading, MonthNav, Seg, Sheet, categoryLabel, confirm,
} from "../ui/components.js";
import { TxGroups, deleteTx } from "../ui/txlist.js";
import { openExport, openSheetImport } from "./sheetio.js";

const PAGE = 200;

/** Filtros a partir do endereço; o período padrão é o mês atual (atrasados e revisão olham todo o período). */
export function filtersFrom(query) {
  const wide = query.status === "atrasado" || query.review === "1";
  const period = query.period || (query.start || query.end ? "custom" : wide ? "tudo" : "mes");
  const month = query.month ? `${query.month.slice(0, 7)}-01` : f.monthStart(f.today());
  let start = null;
  let end = null;
  if (period === "mes") [start, end] = [month, f.monthEnd(month)];
  if (period === "custom") [start, end] = [query.start || null, query.end || null];
  return {
    period, month, start, end, kind: query.kind || "", status: query.status || "", account_id: query.account_id || "",
    category_id: query.category_id ?? "", q: query.q || "", review: query.review === "1", series_id: query.series_id || "",
    invoice_id: query.invoice_id || "", import_id: query.import_id || "",
  };
}
export const apiFilters = (flt, extra = {}) => ({
  start: flt.start, end: flt.end, kind: flt.kind, status: flt.status, account_id: flt.account_id, category_id: flt.category_id,
  q: flt.q, review: flt.review ? "true" : null, series_id: flt.series_id, invoice_id: flt.invoice_id, import_id: flt.import_id, ...extra,
});

export function Transactions({ route }) {
  const { person, status } = useStore();
  const flt = filtersFrom(route.query);
  const [pages, setPages] = useState(1);
  const [panel, setPanel] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState(new Set());
  const [q, setQ] = useState(flt.q);
  const key = JSON.stringify(apiFilters(flt)) + person;
  useEffect(() => { setPages(1); setSelected(new Set()); }, [key]);
  const url = withPerson(`/api/transactions${qs({ ...apiFilters(flt), limit: PAGE * pages })}`, person);
  const { data, error, loading } = useData(url);

  const update = (patch) => go("/lancamentos", { ...route.query, ...patch }, { replace: true });
  useEffect(() => {
    if (q === flt.q) return undefined;
    const t = setTimeout(() => update({ q }), 300);
    return () => clearTimeout(t);
  }, [q]);

  const toggle = (id) => setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const active = [
    flt.kind && ["kind", { despesa: "Despesas", receita: "Receitas", transferencia: "Transferências" }[flt.kind]],
    flt.status && ["status", { pago: "Pagos", pendente: "Pendentes", atrasado: "Atrasados" }[flt.status]],
    flt.account_id && ["account_id", getState().accounts.find((a) => String(a.id) === String(flt.account_id))?.name || "Conta"],
    flt.category_id !== "" && ["category_id", flt.category_id === "0" ? "Sem categoria" : categoryLabel(Number(flt.category_id))],
    flt.review && ["review", "Para revisar"],
    flt.series_id && ["series_id", "Da recorrência/parcelamento"],
    flt.import_id && ["import_id", "Da importação"],
    flt.period === "tudo" && ["period", "Todo o período"],
    flt.period === "custom" && ["period", `${f.dmy(flt.start) || "início"} a ${f.dmy(flt.end) || "hoje"}`],
  ].filter(Boolean);

  const others = active.filter(([k]) => k !== "period").length;
  const exp = {
    xlsx: withPerson(`/api/transactions/export.xlsx${qs(apiFilters(flt))}`, person),
    csv: withPerson(`/api/transactions/export.csv${qs(apiFilters(flt))}`, person),
    what: `${flt.period === "mes" ? `Os lançamentos de ${f.monthLabel(flt.month)}` : flt.period === "tudo" ? "Todos os lançamentos"
      : `Os lançamentos de ${f.dmy(flt.start) || "o início"} a ${f.dmy(flt.end) || "hoje"}`}${others || flt.q ? ", com os filtros escolhidos" : ""}.`,
  };
  const toggleSelecting = () => { setSelecting(!selecting); setSelected(new Set()); };
  const t = data?.totals;
  return html`<div class="stack">
    <div class="toolbar">
      ${flt.period === "mes" ? html`<${MonthNav} month=${flt.month} onChange=${(m) => update({ month: m.slice(0, 7) })} />` : null}
      <div class="row nowrap grow" style="min-width:min(100%, 320px)">
        <input class="input search" type="search" placeholder="Buscar" aria-label="Buscar descrição ou observação" value=${q} onInput=${(e) => setQ(e.target.value)} />
        <button class=${`btn ${panel || active.length ? "primary" : ""}`} onClick=${() => setPanel(!panel)}><${Icon} name="filter" />Filtros${active.length ? ` (${active.length})` : ""}</button>
        ${selecting ? html`<button class="btn mobile-only" onClick=${toggleSelecting}>Cancelar</button>`
          : html`<button class="icon-btn mobile-only" aria-label="Mais ações" onClick=${() => moreActions(toggleSelecting, exp)}><${Icon} name="more" /></button>`}
      </div>
      <button class="btn desktop-only" onClick=${toggleSelecting}>${selecting ? "Cancelar" : "Selecionar"}</button>
      <button class="btn ghost desktop-only" onClick=${openSheetImport}><${Icon} name="upload" />Importar</button>
      <button class="btn ghost desktop-only" onClick=${() => openExport(exp)}><${Icon} name="download" />Exportar</button>
    </div>

    ${panel ? html`<div class="card form">
      <div class="grid cols-2">
        <${Field} label="Tipo"><${Seg} value=${flt.kind} onChange=${(kind) => update({ kind })}
          options=${[["", "Todos"], ["despesa", "Despesas"], ["receita", "Receitas"], ["transferencia", "Transferências"]]} /><//>
        <${Field} label="Situação"><${Seg} value=${flt.status} onChange=${(s) => update({ status: s })}
          options=${[["", "Todas"], ["pago", "Pagos"], ["pendente", "Pendentes"], ["atrasado", "Atrasados"]]} /><//>
        <${Field} label="Conta ou cartão"><${AccountSelect} value=${flt.account_id ? Number(flt.account_id) : null} empty="Todas"
          onChange=${(id) => update({ account_id: id })} /><//>
        <${Field} label="Categoria"><select value=${flt.category_id} onChange=${(e) => update({ category_id: e.target.value })}>
          <option value="">Todas</option><option value="0">Sem categoria</option>
          ${getState().categories.map((c) => html`<optgroup label=${`${c.name} (${c.kind})`}><option value=${c.id}>${c.name} (todas)</option>
            ${c.children.map((k) => html`<option value=${k.id}>${k.name}</option>`)}</optgroup>`)}</select><//>
        <${Field} label="Período"><${Seg} value=${flt.period} onChange=${(period) => update({ period, start: null, end: null })}
          options=${[["mes", "Mês"], ["custom", "Escolher datas"], ["tudo", "Tudo"]]} /><//>
        ${flt.period === "custom" ? html`<div class="two form">
          <${Field} label="De"><input type="date" value=${flt.start || ""} onChange=${(e) => update({ period: "custom", start: e.target.value })} /><//>
          <${Field} label="Até"><input type="date" value=${flt.end || ""} onChange=${(e) => update({ period: "custom", end: e.target.value })} /><//></div>` : null}
      </div>
      <div class="row between">
        <label class="check"><input type="checkbox" class="switch" checked=${flt.review} onChange=${(e) => update({ review: e.target.checked ? "1" : null })} />
          <span>Só importados para revisar</span></label>
        <button class="link" onClick=${() => { setQ(""); go("/lancamentos", flt.period === "mes" ? { month: flt.month.slice(0, 7) } : {}, { replace: true }); }}>Limpar filtros</button>
      </div>
    </div>` : active.length ? html`<div class="chips">${active.map(([k, label]) => html`<button class="chip on" onClick=${() => update({ [k]: null, ...(k === "period" ? { start: null, end: null } : {}) })}>${label} ✕</button>`)}</div>` : null}

    ${t ? html`<div class="card tight"><div class="stats" style="padding:8px 0">
      <div class="stat"><div class="label">Receitas</div><div class="value money pos">${f.money(t.receitas)}</div></div>
      <div class="stat"><div class="label">Despesas</div><div class="value money">${f.money(t.despesas)}</div></div>
      <div class="stat"><div class="label">Resultado</div><div class=${`value money ${t.resultado < 0 ? "neg" : ""}`}>${f.money(t.resultado)}</div></div>
      ${t.pendente ? html`<div class="stat"><div class="label">Pendente</div><div class="value money warn">${f.signed(t.pendente)}</div></div>` : null}
    </div></div>` : null}

    ${flt.review && data?.items?.length ? html`<${ReviewHelp} ai=${status?.ai} />` : null}

    <div class="card">
      ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : !data.items.length
        ? html`<${Empty} icon="list" title="Nenhum lançamento">${active.length || flt.q ? "Nada com esses filtros." : "Toque em + para lançar uma despesa ou receita."}<//>`
        : html`<${TxGroups} items=${data.items} selecting=${selecting} selected=${selected} onToggle=${toggle} onDelete=${deleteTx} />
          ${data.count > data.items.length ? html`<div class="row" style="justify-content:center;padding-top:12px">
            <button class="btn" disabled=${loading} onClick=${() => setPages(pages + 1)}>Carregar mais (${data.count - data.items.length})</button></div>` : null}`}
    </div>
    ${selecting ? html`<${SelectionBar} selected=${selected} items=${data?.items || []} onAll=${() => setSelected(new Set((data?.items || []).map((x) => x.id)))}
      onDone=${() => { setSelecting(false); setSelected(new Set()); }} />` : null}
  </div>`;
}

function ReviewHelp({ ai }) {
  const run = async () => {
    const r = await api.post("/api/transactions/categorize-ai", {});
    toast(r.categorized ? `IA categorizou ${r.categorized} de ${r.pending}` : "A IA não encontrou categorias para estes");
    changed();
  };
  return html`<div class="alert info"><${Icon} name="info" /><span class="grow small">Confira a categoria dos importados: abra um lançamento
    e salve, ou selecione vários e aplique uma categoria. Cada correção vira regra para os próximos extratos.</span>
    ${ai ? html`<${AsyncButton} cls="btn sm" onClick=${run}><${Icon} name="sparkle" />Categorizar com IA<//>` : null}</div>`;
}

function SelectionBar({ selected, items, onAll, onDone }) {
  const [cat, setCat] = useState(null);
  const n = selected.size;
  const apply = async () => {
    if (!n) return toast("Selecione lançamentos");
    const r = await api.post("/api/transactions/bulk-category", { ids: [...selected], category_id: cat });
    toast(`${f.plural(r.updated, "lançamento categorizado", "lançamentos categorizados")}`);
    changed();
    onDone();
  };
  const remove = async () => {
    if (!n) return toast("Selecione lançamentos");
    if (!(await confirm({ title: `Excluir ${f.plural(n, "lançamento", "lançamentos")}?`, danger: true, ok: "Excluir",
      message: "Saem do extrato e dos saldos. Em recorrências e parcelamentos, só as ocorrências selecionadas saem; transferências saem dos dois lados." }))) return;
    const r = await api.post("/api/transactions/bulk-delete", { ids: [...selected] });
    toast(f.plural(r.removed, "lançamento excluído", "lançamentos excluídos"));
    changed();
    onDone();
  };
  const kind = items.find((t) => selected.has(t.id))?.kind;
  return html`<div class="selbar">
    <b class="small">${f.plural(n, "selecionado", "selecionados")}</b>
    <button class="link" onClick=${onAll}>Todos</button>
    <span class="grow"></span>
    <select class="input sm" style="max-width:220px" value=${cat ?? ""} onChange=${(e) => setCat(e.target.value ? Number(e.target.value) : null)} aria-label="Categoria">
      <option value="">Sem categoria</option>
      ${getState().categories.filter((c) => !kind || kind === "transferencia" || c.kind === kind).map((c) => html`<optgroup label=${c.name}>
        <option value=${c.id}>${c.name}</option>${c.children.map((k) => html`<option value=${k.id}>${k.name}</option>`)}</optgroup>`)}
    </select>
    <${AsyncButton} cls="btn primary sm" onClick=${apply}>Aplicar<//>
    <${AsyncButton} cls="btn danger sm" onClick=${remove}><${Icon} name="trash" />Excluir<//>
  </div>`;
}

export const transactionsHref = (query) => href("/lancamentos", query);

/** No celular, as ações menos usadas ficam num menu. */
const moreActions = (toggleSelecting, exp) => openSheet((close) => html`<${Sheet} title="Lançamentos" close=${close}>
  <div class="list">
    <${Item} icon="check" title="Selecionar vários" desc="Para excluir ou mudar a categoria de uma vez" onClick=${() => { close(); toggleSelecting(); }} />
    <${Item} icon="upload" title="Importar planilha" desc="Despesas e receitas de uma planilha (.xlsx)" onClick=${() => { close(); openSheetImport(); }} />
    <${Item} icon="bank" title="Importar extrato do banco" desc="OFX ou CSV da conta ou do cartão" href="#/ajustes/importar" onClick=${() => close()} />
    <${Item} icon="download" title="Exportar" desc="Planilha (.xlsx) ou CSV dos lançamentos filtrados" onClick=${() => { close(); openExport(exp); }} />
  </div><//>`);
