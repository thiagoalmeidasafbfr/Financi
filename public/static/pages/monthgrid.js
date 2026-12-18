// Mês a mês: o planejamento como planilha. Uma linha por recorrência, parcela, conta agendada ou categoria,
// uma coluna por mês. Tocar num valor muda só aquele mês ou daquele mês em diante, exclui o mês ou encerra a série;
// tocar numa célula vazia lança ali; tocar no nome abre a linha e permite movê-la para outra seção ou grupo.
// Os totais e o saldo previsto são os mesmos da Projeção.
import { html, useEffect, useState } from "../vendor/preact-htm.js";
import { api, qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { go } from "../lib/router.js";
import { changed, openSheet, toast, useData, useStore, withPerson } from "../lib/store.js";
import {
  AsyncButton, Empty, ErrorBox, Icon, Loading, MoneyInput, Seg, Sheet, Tabs, confirm,
} from "../ui/components.js";
import { TxGroups, deleteTx } from "../ui/txlist.js";
import { editTransaction, openEntry } from "./entry.js";
import { openGroupSheet, openRowSheet } from "./gridgroups.js";
import { PLAN_TABS, openSeries } from "./planning.js";

const KIND_LABEL = { recorrente: "Recorrente", parcelado: "Parcelado", emprestimo: "Empréstimo" };
const cellText = (c) => (c ? `${Number(c.v) < 0 ? "−" : ""}${f.number(Math.abs(Number(c.v)))}` : "");

export function MonthGrid({ route }) {
  const { person } = useStore();
  const months = route.query.meses === "6" ? 6 : 12;
  const { data, error } = useData(withPerson(`/api/planning/grid${qs({ months })}`, person));
  const [edit, setEdit] = useState(null);
  const [flash, setFlash] = useState(null);
  useEffect(() => {
    if (!flash) return undefined;
    const t = setTimeout(() => setFlash(null), 1500);
    return () => clearTimeout(t);
  }, [flash]);

  const head = html`<${Tabs} items=${PLAN_TABS} current="#/planejamento" />`;
  if (error && !data) return html`<div class="stack">${head}<${ErrorBox} error=${error} /></div>`;
  if (!data) return html`<div class="stack">${head}<${Loading} /></div>`;

  const t = data.totals;
  const late = Number(t.late_entradas) || Number(t.late_saidas);
  const empty = data.sections.every((s) => !s.rows.length);
  const cols = data.months.length + (late ? 1 : 0) + 1;
  const open = (row, i, cell, el) => {
    const month = i === "late" ? null : data.months[i];
    if (!cell) newHere(row, month);
    else if (cell.ids.length === 1 && row.editable) setEdit({ row, i, cell, month, rect: el.getBoundingClientRect() });
    else openCellList({ title: row.label, sub: month ? f.monthLabel(month) : "Em atraso", ids: cell.ids });
  };
  const saved = (row, i) => { setFlash(`${row.key}:${i}`); setEdit(null); };
  const editGroup = (id) => openGroupSheet({ data, group: data.groups.find((g) => g.id === id) });
  const rowSheet = (r, s) => openRowSheet({ row: r, sectionKey: s.key, data, hint: rowHint(r), open: () => openRow(r, data), openLabel: openLabel(r),
    remove: r.type === "series" || r.type === "scheduled" ? () => removeRow(r) : null });

  const Cell = ({ row, i, cell }) => {
    const cls = [i === 0 ? "now" : "", i === "late" ? "late" : "", cell ? "cell" : "empty-cell cell", cell && cell.paid === cell.ids.length ? "paid" : "",
      edit && edit.row.key === row.key && edit.i === i ? "editing" : "", flash === `${row.key}:${i}` ? "flash" : ""].join(" ");
    if (i === "late" && !cell) return html`<td class="late"></td>`;
    return html`<td class=${cls} tabindex="0" data-month=${i === "late" ? "atraso" : data.months[i].slice(0, 7)} title=${cell ? `${row.label}: ${f.money(Math.abs(cell.v))}${cell.paid === cell.ids.length ? " (pago)" : ""}` : "Lançar neste mês"}
      onClick=${(e) => open(row, i, cell, e.currentTarget)} onKeyDown=${(e) => e.key === "Enter" && open(row, i, cell, e.currentTarget)}>${cellText(cell)}</td>`;
  };

  const rowTr = (r, s, inSub) => html`<tr key=${r.key} class=${inSub ? "in-sub" : ""}>
    <td class="lbl"><div class="name"><button onClick=${() => rowSheet(r, s)} title=${r.label}><span class="ellipsis" style="display:block">${r.label}</span>
      <small>${rowHint(r)}</small></button>
      ${r.type === "series" || r.type === "scheduled" ? html`<span class="row-tools">
        <button class="icon-btn sm plain" aria-label=${`Excluir ${r.label}`} title="Excluir a linha" onClick=${() => removeRow(r)}><${Icon} name="trash" /></button></span>` : null}
    </div></td>
    ${late ? html`<${Cell} row=${r} i="late" cell=${r.late} />` : null}
    ${r.cells.map((c, i) => html`<${Cell} row=${r} i=${i} cell=${c} />`)}
  </tr>`;
  const hintTr = (key, inSub) => html`<tr class=${`hint-row ${inSub ? "in-sub" : ""}`} key=${`vazio-${key}`}>
    <td class="lbl" title="Toque no nome de uma linha e escolha este grupo">Sem linhas ainda</td>
    ${late ? html`<td class="late"></td>` : null}${data.months.map((m) => html`<td key=${m}></td>`)}</tr>`;

  return html`<div class="stack">
    ${head}
    <div class="card grid-card">
      <div class="grid-tools">
        <span class="small muted grow">Toque num valor para mudar só aquele mês ou dali em diante; no nome da linha, para abrir ou mudar de grupo. Valores em R$.</span>
        <${Seg} value=${String(months)} onChange=${(m) => go("/planejamento", { meses: m === "6" ? "6" : null }, { replace: true })}
          options=${[["6", "6 meses"], ["12", "12 meses"]]} />
        <button class="btn sm" onClick=${() => openGroupSheet({ data })}><${Icon} name="list" />Novo grupo</button>
        <button class="btn sm primary" onClick=${() => openEntry()}><${Icon} name="plus" />Nova linha</button>
      </div>
      ${empty ? html`<${Empty} icon="grid" title="Nada planejado ainda">Lance o aluguel, o salário ou uma compra parcelada com “Repetir” ou “Parcelar”:
        cada um vira uma linha aqui, com um valor por mês que você muda quando precisar.<//>` : html`<div class="grid-wrap"><table class="sheet-grid">
        <thead><tr><th class="lbl">Mês</th>${late ? html`<th class="late">Em atraso</th>` : null}
          ${data.months.map((m, i) => html`<th class=${i === 0 ? "now" : ""}>${f.monthShort(m)}</th>`)}</tr></thead>
        <tbody>
          ${data.sections.map((s) => (s.custom || s.rows.length || s.groups.length || (s.key === "dia_a_dia" && data.budget) ? html`
            <tr class=${`sec ${s.custom ? "custom" : ""}`}><td class="lbl">${s.custom ? html`<div class="name">
                <button class="grp" title="Editar o grupo" onClick=${() => editGroup(s.group_id)}><span class="ellipsis">${s.title}</span><${Icon} name="edit" /></button></div>` : s.title}</td>
              ${late ? html`<td class="late">${Number(s.late) ? f.number(s.late) : ""}</td>` : null}
              ${s.totals.map((v, i) => html`<td class=${i === 0 ? "now" : ""}>${Number(v) ? f.number(v) : ""}</td>`)}</tr>
            ${s.rows.filter((r) => !s.groups.some((g) => g.id === r.group_id)).map((r) => rowTr(r, s))}
            ${s.custom && !s.rows.length ? hintTr(s.key) : null}
            ${s.groups.map((g) => {
              const mine = s.rows.filter((r) => r.group_id === g.id);
              return html`<tr class="sub" key=${`g${g.id}`}><td class="lbl"><div class="name">
                  <button class="grp" title="Editar o subgrupo" onClick=${() => editGroup(g.id)}><span class="ellipsis">${g.name}</span><${Icon} name="edit" /></button></div></td>
                  ${late ? html`<td class="late">${Number(g.late) ? f.number(g.late) : ""}</td>` : null}
                  ${g.totals.map((v, i) => html`<td class=${i === 0 ? "now" : ""}>${Number(v) ? f.number(v) : ""}</td>`)}</tr>
                ${mine.map((r) => rowTr(r, s, true))}${mine.length ? null : hintTr(`g${g.id}`, true)}`;
            })}
            ${s.key === "dia_a_dia" && data.budget ? html`<tr class="info"><td class="lbl" title="O que ainda pode ser gasto nas categorias com limite">Orçamento ainda livre</td>
              ${late ? html`<td class="late"></td>` : null}${data.budget.map((v, i) => html`<td class=${i === 0 ? "now" : ""}>${Number(v) ? f.number(v) : ""}</td>`)}</tr>` : null}
          ` : null))}
          <tr class="total first"><td class="lbl">Entradas</td>${late ? html`<td class="late">${Number(t.late_entradas) ? f.number(t.late_entradas) : ""}</td>` : null}
            ${t.entradas.map((v, i) => html`<td class=${i === 0 ? "now" : ""}>${f.number(v)}</td>`)}</tr>
          <tr class="total"><td class="lbl">Saídas</td>${late ? html`<td class="late">${Number(t.late_saidas) ? f.number(t.late_saidas) : ""}</td>` : null}
            ${t.saidas.map((v, i) => html`<td class=${i === 0 ? "now" : ""}>${f.number(v)}</td>`)}</tr>
          <tr class="total"><td class="lbl">Resultado do mês</td>${late ? html`<td class="late"></td>` : null}
            ${t.resultado.map((v, i) => html`<td class=${`${i === 0 ? "now" : ""} ${Number(v) < 0 ? "warn" : ""}`}>${cellText({ v })}</td>`)}</tr>
          <tr class="saldo"><td class="lbl" title=${`Saldo hoje: ${f.money(data.saldo_atual)}`}>Saldo previsto</td>${late ? html`<td></td>` : null}
            ${t.saldo.map((v, i) => html`<td class=${`${i === 0 ? "now" : ""} ${Number(v) < 0 ? "neg" : ""}`}>${cellText({ v })}</td>`)}</tr>
        </tbody>
      </table></div>`}
      ${!empty ? html`<p class="xs muted" style="padding:12px 16px 16px">Saldo previsto: contas hoje (${f.money(data.saldo_atual)}) + entradas − saídas,
        com as faturas no vencimento e o orçamento ainda livre como gasto. “Em atraso” são lançamentos pendentes de meses anteriores.
        ${cols > 7 ? " Arraste a tabela para o lado para ver mais meses." : ""}</p>` : null}
    </div>
    ${edit ? html`<${CellEditor} e=${edit} close=${() => setEdit(null)} saved=${saved} />` : null}
  </div>`;
}

function rowHint(r) {
  if (r.type === "series") return [KIND_LABEL[r.series_kind], r.series_kind === "recorrente" ? f.FREQ[r.frequency] : null].filter(Boolean).join(" · ");
  if (r.type === "scheduled") return "agendado";
  if (r.type === "category") return "gasto do mês";
  return "avulsas";
}

function openLabel(r) {
  if (r.type === "series") return r.series_kind === "parcelado" ? "Abrir parcelamento" : r.series_kind === "emprestimo" ? "Abrir empréstimo" : "Abrir recorrência";
  if (r.type === "category") return "Ver no extrato";
  return "Ver lançamentos";
}

/** O que a linha abre: a recorrência/parcelamento, os lançamentos agendados ou o extrato da categoria. */
async function openRow(r, data) {
  if (r.type === "series") {
    const list = await api.get(`/api/series${qs({ kind: r.series_kind })}`);
    const s = list.find((x) => x.id === r.series_id);
    if (s) openSeries(s);
    else go("/lancamentos", { period: "tudo", series_id: r.series_id });
    return;
  }
  if (r.type === "category") {
    go("/lancamentos", { category_id: r.category_id ?? 0 });
    return;
  }
  const ids = [r.late, ...r.cells].filter(Boolean).flatMap((c) => c.ids);
  openCellList({ title: r.label, sub: `${f.plural(ids.length, "lançamento", "lançamentos")} entre ${f.monthShort(data.months[0])} e ${f.monthShort(data.months.at(-1))}`, ids });
}

/** Exclui a linha: na recorrência abre as opções (encerrar ou excluir tudo); no agendado apaga o que está na tabela. */
async function removeRow(r) {
  if (r.type === "series") {
    const list = await api.get(`/api/series${qs({ kind: r.series_kind })}`);
    const s = list.find((x) => x.id === r.series_id);
    if (s) openSeries(s);
    return;
  }
  const ids = [r.late, ...r.cells].filter(Boolean).flatMap((c) => c.ids);
  if (!(await confirm({ title: `Excluir “${r.label}”?`, danger: true, ok: "Excluir",
    message: `${f.plural(ids.length, "lançamento agendado sai", "lançamentos agendados saem")} da tabela e do extrato.` }))) return;
  const res = await api.post("/api/transactions/bulk-delete", { ids });
  toast(f.plural(res.removed, "lançamento excluído", "lançamentos excluídos"));
  changed();
}

/** Editor da célula: valor do mês, e as ações daquele mês. */
function CellEditor({ e, close, saved }) {
  const { row, i, cell, month, rect } = e;
  const [amount, setAmount] = useState(Math.abs(Number(cell.v)));
  const [busy, setBusy] = useState(false);
  const where = month ? f.monthName(month) : "atraso";
  useEffect(() => {
    const onKey = (ev) => { if (ev.key === "Escape") close(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const id = cell.ids[0];
  const series = row.type === "series";
  const run = async (fn, message) => {
    if (busy) return;
    setBusy(true);
    try {
      await fn();
      toast(message);
      changed();
      saved(row, i);
    } catch { /* o aviso já apareceu */ } finally { setBusy(false); }
  };
  const save = (scope) => {
    if (!amount) return toast("Informe o valor");
    if (Math.abs(amount - Math.abs(Number(cell.v))) < 0.005 && scope === "one") return close();
    return run(() => api.put(`/api/transactions/${id}${qs({ scope: scope === "one" ? null : scope })}`, { amount }),
      scope === "one" ? `${row.label}: ${f.money(amount)} só em ${where}` : `${row.label}: ${f.money(amount)} de ${where} em diante`);
  };
  const removeOne = () => run(() => api.del(`/api/transactions/${id}`), `${row.label} excluído de ${where}`);
  const stop = async () => {
    close(); // a confirmação abre por cima da tabela, não do editor
    if (!(await confirm({ title: `Encerrar “${row.label}”?`, ok: "Encerrar", danger: true,
      message: `As ocorrências de ${where} em diante saem da tabela. As anteriores ficam como estão.` }))) return;
    const r = await api.del(`/api/transactions/${id}${qs({ scope: "next" })}`);
    toast(`${row.label} encerrado a partir de ${where} (${f.plural(r.removed, "lançamento removido", "lançamentos removidos")})`);
    changed();
  };
  const pay = () => run(() => api.post(`/api/transactions/${id}/pay`, {}), row.tx_kind === "receita" ? "Marcado como recebido" : "Marcado como pago");

  const W = 320;
  const H = series ? 330 : 280;
  const left = Math.max(12, Math.min(rect.left, window.innerWidth - W - 12));
  const top = rect.bottom + 6 + H > window.innerHeight ? Math.max(12, rect.top - H - 6) : rect.bottom + 6;
  return html`<div class="cell-pop-backdrop" onClick=${close}></div>
    <div class="cell-pop" role="dialog" aria-label=${`${row.label}, ${where}`} style=${`left:${left}px;top:${top}px`}>
      <div class="row between nowrap"><div style="min-width:0"><b class="ellipsis" style="display:block">${row.label}</b>
        <span class="small muted">${month ? f.monthLabel(month) : "Em atraso"} · ${cell.paid ? (row.tx_kind === "receita" ? "recebido" : "pago") : "pendente"}</span></div>
        <button class="icon-btn sm" aria-label="Fechar" onClick=${close}><${Icon} name="x" /></button></div>
      <${MoneyInput} big autofocus value=${amount} onInput=${setAmount} aria-label="Valor"
        onKeyDown=${(ev) => { if (ev.key === "Enter") { ev.preventDefault(); save("one"); } }} />
      <div class="acts">
        <button class="btn primary" disabled=${busy} onClick=${() => save("one")}>Só em ${where}</button>
        ${series && month ? html`<button class="btn" disabled=${busy} onClick=${() => save("next")}>De ${where} em diante</button>` : null}
      </div>
      <div class="more-acts small">
        ${!cell.paid ? html`<button class="link" onClick=${pay}>${row.tx_kind === "receita" ? "Marcar recebido" : "Marcar pago"}</button>` : null}
        <button class="link" style="color:var(--neg)" onClick=${removeOne}>Excluir ${month ? `de ${where}` : "este"}</button>
        ${series && month ? html`<button class="link" style="color:var(--neg)" onClick=${stop}>Encerrar daqui em diante</button>` : null}
        <button class="link" onClick=${() => { close(); editTransaction(id); }}>Abrir lançamento</button>
      </div>
    </div>`;
}

/** Célula vazia: lança naquele mês, já com a descrição, conta e categoria da linha. */
function newHere(row, month) {
  const today = f.today();
  const date = !month || month <= today && f.monthEnd(month) >= today ? today : month;
  const defaults = { date, kind: row.tx_kind || "despesa" };
  if (row.type === "series" || row.type === "scheduled") Object.assign(defaults, { description: row.label, account_id: row.account_id, category_id: row.category_id, amount: row.amount ? Number(row.amount) : null });
  if (row.type === "category") defaults.category_id = row.category_id;
  openEntry({ defaults });
}

/** Vários lançamentos numa célula (ou a linha toda): a lista, com abrir e excluir cada um. */
const openCellList = ({ title, sub, ids }) => openSheet((close) => html`<${CellList} title=${title} sub=${sub} ids=${ids} close=${close} />`, { wide: true });

function CellList({ title, sub, ids, close }) {
  const [gone, setGone] = useState(new Set());
  const { data, error } = useData(`/api/transactions${qs({ ids: ids.join(","), limit: 1000 })}`);
  const items = (data?.items || []).filter((t) => !gone.has(t.id));
  const remove = async (t) => { if (await deleteTx(t)) setGone((g) => new Set([...g, t.id])); };
  const removeAll = async () => {
    if (!(await confirm({ title: `Excluir ${f.plural(items.length, "lançamento", "lançamentos")}?`, danger: true, ok: "Excluir",
      message: "Só os lançamentos desta lista saem; recorrências e parcelamentos seguem nos outros meses." }))) return;
    const r = await api.post("/api/transactions/bulk-delete", { ids: items.map((t) => t.id) });
    toast(f.plural(r.removed, "lançamento excluído", "lançamentos excluídos"));
    changed();
    close(true);
  };
  return html`<${Sheet} title=${title} close=${close} foot=${items.length > 1 ? html`<${AsyncButton} cls="btn danger" onClick=${removeAll}>Excluir todos<//>` : null}>
    <p class="small muted">${sub}. Toque para editar; a lixeira exclui.</p>
    ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : !items.length ? html`<${Empty} icon="check">Nada aqui.<//>`
      : html`<${TxGroups} items=${items} onDelete=${remove} />`}<//>`;
}
