// Relatórios: visão geral com insights, receitas × despesas (mensal ou anual), por categoria, evolução do saldo e projeção. Exporta CSV.
import { html, useState } from "../vendor/preact-htm.js";
import { qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { go } from "../lib/router.js";
import { useData, useStore, withPerson } from "../lib/store.js";
import { Bars, Donut, Line, MiniBars } from "../ui/charts.js";
import { Delta, Empty, ErrorBox, Icon, Loading, MonthNav, Progress, Seg } from "../ui/components.js";
import { Overview } from "./insights.js";

const VIEWS = [["geral", "Visão geral"], ["resumo", "Resumo"], ["categorias", "Categorias"], ["saldo", "Saldo"], ["projecao", "Projeção"]];

export function Reports({ route }) {
  const view = route.query.view || "geral";
  const set = (patch) => go("/relatorios", { ...route.query, ...patch }, { replace: true });
  return html`<div class="stack">
    <${Seg} value=${view} options=${VIEWS} onChange=${(v) => go("/relatorios", { view: v }, { replace: true })} />
    ${view === "geral" ? html`<${Overview} q=${route.query} set=${set} />` : null}
    ${view === "resumo" ? html`<${Summary} q=${route.query} set=${set} />` : null}
    ${view === "categorias" ? html`<${Categories} q=${route.query} set=${set} />` : null}
    ${view === "saldo" ? html`<${Balance} q=${route.query} set=${set} />` : null}
    ${view === "projecao" ? html`<${Projection} q=${route.query} set=${set} />` : null}
  </div>`;
}

const YearNav = ({ year, onChange }) => html`<div class="month-nav">
  <button class="icon-btn" aria-label="Ano anterior" onClick=${() => onChange(year - 1)}><${Icon} name="left" /></button>
  <span class="label" style="min-width:64px">${year}</span>
  <button class="icon-btn" aria-label="Próximo ano" onClick=${() => onChange(year + 1)}><${Icon} name="right" /></button></div>`;

function Summary({ q, set }) {
  const { person } = useStore();
  const by = q.by || "mes";
  const thisYear = Number(f.today().slice(0, 4));
  const year = q.ano ? Number(q.ano) : null;
  let start;
  let end;
  if (by === "ano") [start, end] = [`${thisYear - 4}-01-01`, `${thisYear}-12-31`];
  else if (year) [start, end] = [`${year}-01-01`, `${year}-12-31`];
  else [start, end] = [f.addMonths(f.today(), -11), f.monthEnd(f.today())];
  const { data, error } = useData(withPerson(`/api/reports/summary${qs({ start, end, by: by === "ano" ? "year" : "month" })}`, person));
  const label = (p) => (by === "ano" ? p.slice(0, 4) : f.monthAbbr(p));
  // períodos antes do primeiro lançamento não entram (nem no gráfico nem na média)
  const first = data ? data.rows.findIndex((r) => Number(r.receitas) || Number(r.despesas)) : -1;
  const rows = data ? (first > 0 ? data.rows.slice(first) : data.rows) : [];
  const average = rows.length ? Number(data.totals.despesas) / rows.length : 0;
  return html`<div class="stack">
    <div class="toolbar">
      <${Seg} value=${by} onChange=${(b) => set({ by: b, ano: null })} options=${[["mes", "Mensal"], ["ano", "Anual"]]} />
      ${by === "mes" ? html`<${Seg} value=${year ? "ano" : "12m"} onChange=${(x) => set({ ano: x === "ano" ? thisYear : null })} options=${[["12m", "Últimos 12 meses"], ["ano", "Por ano"]]} />` : null}
      ${by === "mes" && year ? html`<${YearNav} year=${year} onChange=${(y) => set({ ano: y })} />` : null}
      <span class="grow"></span>
      <a class="btn ghost" href=${withPerson(`/api/transactions/export.csv${qs({ start, end })}`, person)} download><${Icon} name="download" />Exportar CSV</a>
    </div>
    ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : html`
      <div class="tiles four">
        <div class="tile lime"><div class="top">Receitas<span class="ic"><${Icon} name="in" /></span></div>
          <span class="val money">${f.money(data.totals.receitas)}</span><${MiniBars} values=${rows.map((r) => r.receitas)} /></div>
        <div class="tile purple"><div class="top">Despesas<span class="ic"><${Icon} name="out" /></span></div>
          <span class="val money">${f.money(data.totals.despesas)}</span><${MiniBars} values=${rows.map((r) => r.despesas)} /></div>
        <div class="tile plain"><div class="top">Resultado</div>
          <span class=${`val money ${data.totals.resultado < 0 ? "neg" : ""}`}>${f.money(data.totals.resultado)}</span>
          <span class="xs muted">${data.totals.receitas ? `${f.pct(data.totals.resultado / data.totals.receitas)} da receita poupado` : ""}</span></div>
        <div class="tile plain"><div class="top">Média ${by === "ano" ? "anual" : "mensal"}</div>
          <span class="val money">${f.money(average)}</span><span class="xs muted">de despesas</span></div>
      </div>
      <div class="card">
        <div class="card-head"><h3>Receitas × despesas</h3><span class="row small muted" style="gap:12px">
          <span><i class="legend-dot a"></i>Receitas</span><span><i class="legend-dot b"></i>Despesas</span></span></div>
        <${Bars} series=${[{ name: "Receitas", cls: "a" }, { name: "Despesas", cls: "b" }]}
          rows=${rows.map((r) => ({ label: label(r.period), title: by === "ano" ? r.period.slice(0, 4) : f.monthLabel(r.period), values: [r.receitas, r.despesas],
            extra: html`<span>Resultado: <b class=${`money ${r.resultado < 0 ? "neg" : "pos"}`}>${f.money(r.resultado)}</b></span>` }))} />
      </div>
      <div class="card"><div class="table-wrap"><table class="t">
        <thead><tr><th>${by === "ano" ? "Ano" : "Mês"}</th><th>Receitas</th><th>Despesas</th><th>Resultado</th><th>Poupado</th></tr></thead>
        <tbody>${rows.slice().reverse().map((r) => html`<tr>
          <td>${by === "ano" ? r.period.slice(0, 4) : html`<a href=${`#/lancamentos?month=${r.period.slice(0, 7)}`}>${f.monthShort(r.period)}</a>`}</td>
          <td class="pos">${f.money(r.receitas)}</td><td>${f.money(r.despesas)}</td>
          <td class=${r.resultado < 0 ? "neg" : ""}>${f.money(r.resultado)}</td><td class="muted">${r.receitas ? f.pct(r.resultado / r.receitas) : "—"}</td></tr>`)}
          <tr class="total"><td>Total</td><td>${f.money(data.totals.receitas)}</td><td>${f.money(data.totals.despesas)}</td><td>${f.money(data.totals.resultado)}</td>
            <td>${data.totals.receitas ? f.pct(data.totals.resultado / data.totals.receitas) : "—"}</td></tr>
        </tbody></table></div>
        <p class="xs muted" style="margin-top:8px">Pela data de competência (compra no cartão conta na data da compra), pagos e pendentes. Transferências e pagamentos de fatura não entram.</p></div>`}
  </div>`;
}

function Categories({ q, set }) {
  const { person } = useStore();
  const kind = q.kind || "despesa";
  const per = q.per || "mes";
  const month = q.month ? `${q.month}-01` : f.monthStart(f.today());
  const year = q.ano ? Number(q.ano) : Number(f.today().slice(0, 4));
  const [start, end] = per === "ano" ? [`${year}-01-01`, `${year}-12-31`] : per === "custom" ? [q.start || month, q.end || f.monthEnd(month)] : [month, f.monthEnd(month)];
  const { data, error } = useData(withPerson(`/api/reports/categories${qs({ start, end, kind })}`, person));
  const [open, setOpen] = useState(-1);
  const rows = data ? data.rows.filter((r) => Number(r.total)) : [];
  return html`<div class="stack">
    <div class="toolbar">
      <${Seg} value=${kind} onChange=${(k) => set({ kind: k })} options=${[["despesa", "Despesas"], ["receita", "Receitas"]]} />
      <${Seg} value=${per} onChange=${(p) => set({ per: p })} options=${[["mes", "Mês"], ["ano", "Ano"], ["custom", "Datas"]]} />
      ${per === "mes" ? html`<${MonthNav} month=${month} onChange=${(m) => set({ month: m.slice(0, 7) })} />` : null}
      ${per === "ano" ? html`<${YearNav} year=${year} onChange=${(y) => set({ ano: y })} />` : null}
      ${per === "custom" ? html`<input class="input" style="width:auto" type="date" value=${start} onChange=${(e) => set({ start: e.target.value })} aria-label="De" />
        <input class="input" style="width:auto" type="date" value=${end} onChange=${(e) => set({ end: e.target.value })} aria-label="Até" />` : null}
    </div>
    ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : html`<div class="card">
      <div class="card-head"><div><h3 class="money">${f.money(data.total)}</h3>
        <span class="small muted">período anterior (${f.dm(data.previous_start)} a ${f.dm(data.previous_end)}/${data.previous_end.slice(2, 4)}): ${f.money(data.previous_total)}${" "}
          <${Delta} now=${data.total} before=${data.previous_total} inverse=${kind === "despesa"} /></span></div></div>
      ${rows.length ? html`<div style="margin:8px 0 16px"><${Donut} parts=${rows.map((r) => ({ label: r.name, value: Number(r.total) }))}
        center=${f.money(data.total).replace(/,\d\d$/, "")} sub=${kind === "despesa" ? "gasto" : "recebido"} /></div>` : null}
      ${!rows.length ? html`<${Empty} icon="chart">Nada neste período.<//>` : rows.map((r) => html`<div key=${r.category_id ?? "none"}>
        <button class="catbar" style="width:100%;background:none;border:0;cursor:pointer;text-align:left" onClick=${() => setOpen(open === (r.category_id ?? 0) ? -1 : (r.category_id ?? 0))}>
          <span class="ellipsis">${r.name} <span class="muted xs">${f.pct(r.pct)}</span></span>
          <span class="row nowrap"><${Delta} now=${r.total} before=${r.previous} inverse=${kind === "despesa"} /><b class="money">${f.money(r.total)}</b></span>
          <${Progress} value=${r.total} max=${rows[0].total} tone=${kind === "receita" ? "pos" : "goal"} /></button>
        ${open === (r.category_id ?? 0) ? html`<div class="list" style="padding:0 0 8px 12px">
          ${r.children.map((k) => html`<a class="item" style="min-height:40px;padding:6px 0" key=${k.category_id} href=${`#/lancamentos?period=custom&start=${start}&end=${end}&category_id=${k.category_id}`}>
            <span class="main"><span class="title small">${k.name}</span></span><span class="end"><span class="money small">${f.money(k.total)}</span>
            <span class="xs muted">antes ${f.money(k.previous)}</span></span></a>`)}
          <a class="link" href=${`#/lancamentos?period=custom&start=${start}&end=${end}&category_id=${r.category_id ?? 0}`}>Ver lançamentos</a></div>` : null}
      </div>`)}
    </div>`}
  </div>`;
}

function Balance({ q, set }) {
  const { person } = useStore();
  const months = Number(q.meses || 12);
  const { data, error } = useData(withPerson(`/api/reports/balance${qs({ months })}`, person));
  return html`<div class="stack">
    <div class="toolbar"><${Seg} value=${String(months)} onChange=${(m) => set({ meses: m })} options=${[["6", "6 meses"], ["12", "12 meses"], ["24", "24 meses"], ["36", "36 meses"]]} /></div>
    ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : html`<div class="card">
      <div class="card-head"><h3>Saldo em contas no fim de cada mês</h3></div>
      <${Line} points=${data.map((p) => ({ label: f.monthAbbr(p.month), title: f.monthLabel(p.month), value: Number(p.balance) }))} />
      <p class="xs muted" style="margin-top:8px">Contas correntes, poupança e dinheiro, só com o que já foi pago ou recebido. O mês atual mostra o saldo de hoje.</p>
    </div>`}
  </div>`;
}

function Projection({ q, set }) {
  const { person } = useStore();
  const months = Number(q.meses || 6);
  const { data, error } = useData(withPerson(`/api/reports/projection${qs({ months })}`, person));
  return html`<div class="stack">
    <div class="toolbar"><${Seg} value=${String(months)} onChange=${(m) => set({ meses: m })} options=${[["3", "3 meses"], ["6", "6 meses"], ["12", "12 meses"], ["24", "24 meses"]]} /></div>
    ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : html`<div class="card">
        <div class="card-head"><h3>Saldo previsto no fim de cada mês</h3></div>
        <${Line} points=${data.months.map((p) => ({ label: f.monthAbbr(p.month), title: f.monthLabel(p.month), value: Number(p.fim) }))} />
      </div>
      <div class="card"><div class="table-wrap"><table class="t">
        <thead><tr><th>Mês</th><th>Entradas</th><th>Saídas</th><th>Faturas</th>${data.com_orcamento ? html`<th>Orçamento</th>` : null}<th>Saldo no fim</th></tr></thead>
        <tbody><tr><td class="muted">Hoje</td><td></td><td></td><td></td>${data.com_orcamento ? html`<td></td>` : null}<td>${f.money(data.saldo_atual)}</td></tr>
          ${data.months.map((r) => html`<tr><td>${f.monthShort(r.month)}</td><td class="pos">${f.money(r.entradas)}</td><td>${f.money(r.saidas)}</td>
          <td>${f.money(r.faturas)}</td>${data.com_orcamento ? html`<td>${f.money(r.orcamento)}</td>` : null}<td class=${r.fim < 0 ? "neg" : ""}><b>${f.money(r.fim)}</b></td></tr>`)}</tbody>
      </table></div>
      <p class="xs muted" style="margin-top:8px">Parte do saldo de hoje e soma o que está lançado como pendente (recorrências, parcelas, empréstimos), as faturas pelo vencimento
        ${data.com_orcamento ? " e o que ainda falta gastar do orçamento de cada categoria" : ""}. Atrasados entram no mês atual.</p></div>`}
  </div>`;
}
