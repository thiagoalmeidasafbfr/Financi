// Consignados (e outros empréstimos): taxas, prazos, saldo para quitar, simulação de quitação numa data
// (desembolso, economia, alívio no caixa e o saldo previsto com e sem), quando o caixa alivia sozinho e qual quitar primeiro.
import { html, useEffect, useState } from "../vendor/preact-htm.js";
import { api, qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { changed, openSheet, toast, useData, useStore, withPerson } from "../lib/store.js";
import {
  AccountSelect, AsyncButton, Badge, CategorySelect, Empty, ErrorBox, Field, Icon, Item, Kpi, Loading, MoneyInput, Progress, Seg, Sheet, Switch, confirm,
} from "../ui/components.js";
import { Bars, Legend } from "../ui/charts.js";
import { LessonHint } from "../ui/lessonhint.js";

/** Taxa em % (já vem multiplicada por 100 do servidor). */
const rate = (v) => (v === null || v === undefined ? "—" : `${Number(v).toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%`);
const n = (v) => Number(v) || 0;

export function Loans() {
  const { person } = useStore();
  const { data, error } = useData(withPerson("/api/loans", person));
  if (error && !data) return html`<${ErrorBox} error=${error} />`;
  if (!data) return html`<${Loading} />`;
  const active = data.loans.filter((l) => l.active);
  const done = data.loans.filter((l) => !l.active);
  return html`<div class="stack">
    <div class="row between wrap">
      <p class="small muted" style="margin:0;max-width:60ch">Taxas, prazos, quanto custa quitar e quanto sobra por mês. Vale para consignados,
        empréstimos, financiamentos e acordos.</p>
      <button class="btn primary" onClick=${() => openLoanForm()}><${Icon} name="plus" />Novo consignado</button>
    </div>
    ${!data.loans.length ? html`<div class="card"><${Empty} icon="loan" title="Nenhum consignado cadastrado">Cadastre cada contrato com a parcela, o prazo
      e a taxa (ou o valor que caiu na conta): as parcelas entram nos lançamentos e o app calcula quanto custa quitar, quanto você economiza e
      quanto sobra no caixa.<//></div>` : null}
    ${active.length ? html`
      <div class="card"><div class="kpis">
        <${Kpi} big label="Para quitar tudo hoje" value=${data.balance} sub=${`em vez de ${f.money(data.total_left)} somando as parcelas`} />
        <${Kpi} label="Parcelas por mês" value=${data.monthly}
          sub=${data.share !== null ? `${rate(data.share)} das suas entradas` : "lance as receitas para ver o peso na renda"} />
        <${Kpi} label="Juros que ainda faltam" value=${data.interest_left} sub=${data.end_date ? `o último termina em ${f.monthShort(data.end_date)}` : null} />
      </div></div>
      <${LoanTable} data=${data} active=${active} />
      <${PayoffPlanner} loans=${active} person=${person} />
      <${NaturalRelief} data=${data} />
      ${active.length > 1 ? html`<${PayFirst} data=${data} />` : null}` : null}
    ${done.length ? html`<div class="card"><div class="card-head"><h3>Encerrados</h3></div>
      <div class="list">${done.map((l) => html`<${LoanRow} key=${l.id} l=${l} />`)}</div></div>` : null}
    <${LessonHint} id="avalanche-ou-bola-de-neve" why="Qual dívida pagar primeiro" />
  </div>`;
}

// ------------------------------------------------------------ contratos
function rateNote(l) {
  if (l.rate_source === "valor recebido") return html`<div class="xs muted">pelo valor recebido</div>`;
  if (!l.rate) return html`<div class="xs warn">sem taxa</div>`;
  return null;
}

function LoanTable({ data, active }) {
  return html`<div class="card">
    <div class="card-head"><h3>Seus contratos</h3><span class="small muted">do maior para o menor juro</span></div>
    <div class="table-wrap desktop-only"><table class="t click">
      <thead><tr><th>Contrato</th><th>Taxa ao mês</th><th>Ao ano</th><th>Parcela</th><th>Pagas</th><th>Termina</th><th>Para quitar hoje</th><th>Juros a vencer</th></tr></thead>
      <tbody>
        ${active.map((l) => html`<tr key=${l.id} onClick=${() => openLoan(l)} tabindex="0" onKeyDown=${(e) => e.key === "Enter" && openLoan(l)}>
          <td><b>${l.name}</b><div class="xs muted">${[f.LOAN_KIND[l.loan_kind], l.creditor].filter(Boolean).join(" · ")}</div></td>
          <td>${rate(l.rate)}${rateNote(l)}</td>
          <td>${rate(l.annual_rate)}</td>
          <td class="money">${f.money(l.installment)}</td>
          <td>${l.total ? `${l.paid} de ${l.total}` : l.paid}<div class="xs muted">faltam ${l.remaining}</div></td>
          <td>${l.end_date ? f.monthShort(l.end_date) : "—"}${l.overdue ? html`<div class="xs neg">${f.plural(l.overdue, "atrasada", "atrasadas")}</div>` : null}</td>
          <td class="money"><b>${f.money(l.balance)}</b></td>
          <td class="money">${f.money(l.interest_left)}</td>
        </tr>`)}
        ${active.length > 1 ? html`<tr class="total"><td>Total</td><td></td><td></td><td class="money">${f.money(data.monthly)}</td><td></td><td></td>
          <td class="money">${f.money(data.balance)}</td><td class="money">${f.money(data.interest_left)}</td></tr>` : null}
      </tbody>
    </table></div>
    <div class="list mobile-only">${active.map((l) => html`<${LoanRow} key=${l.id} l=${l} />`)}</div>
  </div>`;
}

function LoanRow({ l }) {
  const total = l.total || l.paid + (l.remaining || 0);
  return html`<button type="button" class="item" onClick=${() => openLoan(l)}>
    <span class="dot"><${Icon} name="loan" /></span>
    <span class="main"><span class="title">${l.name}</span>
      <span class="desc">${[l.creditor || f.LOAN_KIND[l.loan_kind], l.rate ? `${rate(l.rate)} a.m. (${rate(l.annual_rate)} a.a.)` : "sem taxa"].join(" · ")}</span>
      ${total ? html`<span style="margin-top:6px;max-width:320px"><${Progress} value=${l.paid} max=${total} tone="pos" /></span>` : null}
      <span class="xs muted" style="margin-top:2px">${total ? `${l.paid} de ${total} pagas` : `${l.paid} pagas`}${l.end_date ? ` · termina ${f.monthShort(l.end_date)}` : ""}</span></span>
    <span class="end"><b class="money">${f.money(l.active ? l.balance : l.payoff?.amount || 0)}</b><span class="xs muted">${f.money(l.installment)}/mês</span>
      ${l.overdue ? html`<${Badge} tone="neg">${l.overdue} atrasada${l.overdue > 1 ? "s" : ""}<//>` : l.payoff ? html`<${Badge} tone="pos">quitação ${f.dm(l.payoff.date)}<//>` : null}</span>
  </button>`;
}

// ------------------------------------------------------------ simular a quitação de um ou vários numa data
function PayoffPlanner({ loans, person }) {
  const [on, setOn] = useState(f.today());
  const [off, setOff] = useState(() => new Set()); // os desmarcados (um contrato novo já entra marcado)
  const [account, setAccount] = useState(null);
  const [paid, setPaid] = useState(false);
  const ids = loans.filter((l) => !off.has(l.id)).map((l) => l.id);
  const url = ids.length && on >= f.today() ? withPerson(`/api/loans/simulate${qs({ on, ids: ids.join(","), months: 12 })}`, person) : null;
  const { data: sim, error, loading } = useData(url);
  const toggle = (id, yes) => setOff((s) => { const x = new Set(s); if (yes) x.delete(id); else x.add(id); return x; });
  const register = async () => {
    const qs_ = sim.loans;
    if (!(await confirm({ title: "Registrar quitação", ok: "Registrar",
      message: `${qs_.length === 1 ? qs_[0].name : f.plural(qs_.length, "contrato", "contratos")}: as parcelas a partir de ${f.dmy(on)} saem e entra
        ${qs_.length === 1 ? "um pagamento único" : "um pagamento único por contrato"} somando ${f.money(sim.value)}.` }))) return;
    for (const q of qs_) await api.post(`/api/loans/${q.id}/payoff`, { date: on, account_id: account, paid: paid && on <= f.today() });
    toast(qs_.length === 1 ? "Quitação registrada" : "Quitações registradas");
    changed();
  };
  return html`<div class="card stack">
    <div class="card-head"><h3>Simular quitação</h3></div>
    <div class="planner">
      <div class="stack-sm">
        <${Field} label="Quitar em"><input type="date" value=${on} min=${f.today()} onInput=${(e) => e.target.value && setOn(e.target.value)} /><//>
        ${loans.length > 1 ? html`<div class="field"><span>Quais contratos</span><div class="pick-list">
          ${loans.map((l) => html`<label class="check" key=${l.id}>
            <input type="checkbox" class="cb" checked=${!off.has(l.id)} onChange=${(e) => toggle(l.id, e.target.checked)} />
            <span class="grow" style="min-width:0"><b class="ellipsis">${l.name}</b><small>${rate(l.rate)} a.m. · ${f.money(l.installment)}/mês</small></span></label>`)}
        </div></div>` : null}
      </div>
      <div class="stack-sm">
        ${!ids.length ? html`<p class="small muted">Marque ao menos um contrato.</p>`
          : on < f.today() ? html`<p class="small neg">Escolha hoje ou uma data futura.</p>`
          : error && !sim ? html`<${ErrorBox} error=${error} />`
          : !sim ? html`<${Loading} />` : html`<${PlannerResult} sim=${sim} loading=${loading} />`}
      </div>
    </div>
    ${sim && sim.loans.length && !loading ? html`
      <${CashChart} sim=${sim} />
      ${sim.loans.length > 1 ? html`<div class="table-wrap"><table class="t">
        <thead><tr><th>Contrato</th><th>Para quitar</th><th>Parcelas</th><th>Economia</th><th>Alívio por mês</th></tr></thead>
        <tbody>${sim.loans.map((q) => html`<tr key=${q.id}><td>${q.name}</td><td class="money">${f.money(q.value)}</td><td>${q.installments}</td>
          <td class="money pos">${q.has_rate ? f.money(q.savings) : "—"}</td><td class="money">${Number(q.relief) ? `+${f.money(q.relief)}` : "—"}</td></tr>`)}</tbody>
      </table></div>` : null}
      <div class="row wrap" style="gap:12px;align-items:flex-end">
        <div style="flex:1;min-width:200px"><${Field} label="Sai da conta"><${AccountSelect} which="pay" value=${account} empty="A conta de cada contrato" onChange=${setAccount} /><//></div>
        ${on <= f.today() ? html`<div style="flex:1;min-width:160px"><${Switch} checked=${paid} onChange=${setPaid} label="Já paguei" /></div>` : null}
        <${AsyncButton} cls="btn primary" onClick=${register}>Registrar quitação<//>
      </div>` : null}
  </div>`;
}

function PlannerResult({ sim, loading }) {
  const noRate = sim.loans.filter((q) => !q.has_rate);
  const before = sim.loans.reduce((t, q) => t + q.before, 0);
  const beforeTotal = sim.loans.reduce((t, q) => t + n(q.before_total), 0);
  return html`<div class=${`stack-sm ${loading ? "dim" : ""}`}>
    <div class="row between"><span>Desembolso para quitar</span><b class="money" style="font-size:22px">${f.money(sim.value)}</b></div>
    <dl class="kv">
      <dt>Deixa de pagar</dt><dd>${f.money(sim.total_left)} <span class="muted">(${f.plural(sim.loans.reduce((t, q) => t + q.installments, 0), "parcela", "parcelas")})</span></dd>
      <dt>Economia de juros</dt><dd class="pos">${f.money(sim.savings)}</dd>
      ${Number(sim.relief) ? html`<dt>Alívio no caixa</dt><dd class="pos">+${f.money(sim.relief)}/mês a partir de ${f.monthShort(sim.relief_from)}</dd>` : null}
      ${sim.payback_months ? html`<dt>O desembolso volta em</dt><dd>${f.plural(sim.payback_months, "mês", "meses")} de alívio</dd>` : null}
      ${before ? html`<dt>Até lá ainda paga</dt><dd>${f.plural(before, "parcela", "parcelas")} · ${f.money(beforeTotal)}</dd>` : null}
      <dt>Saldo em conta hoje</dt><dd>${f.money(sim.saldo_atual)}</dd>
    </dl>
    ${n(sim.lowest) < 0 ? html`<div class="alert neg"><${Icon} name="alert" /><span class="grow">Com a quitação o saldo previsto fica negativo
      (chega a <b>${f.money(sim.lowest)}</b>). Escolha uma data mais à frente ou quite menos contratos.</span></div>`
      : n(sim.value) > n(sim.saldo_atual) ? html`<div class="alert"><${Icon} name="info" /><span class="grow">O desembolso é maior que o saldo em conta hoje:
        o gráfico abaixo mostra se até a data o dinheiro já terá entrado.</span></div>` : null}
    ${noRate.length ? html`<p class="small warn">${noRate.map((q) => q.name).join(", ")}: sem a taxa, o valor é a soma das parcelas (sem desconto).
      Informe a taxa ou o valor recebido no contrato.</p>` : null}
  </div>`;
}

/** Saldo previsto no fim de cada mês: sem quitar × quitando na data. */
function CashChart({ sim }) {
  const series = [{ name: "Sem quitar", cls: "b" }, { name: "Quitando", cls: "a" }];
  const rows = sim.months.map((m) => ({
    label: f.monthAbbr(m.month), title: f.monthLabel(m.month), values: [m.antes, m.depois],
    extra: html`<span>Diferença: <b class=${`money ${n(m.depois) - n(m.antes) < 0 ? "neg" : "pos"}`}>${f.signed(n(m.depois) - n(m.antes))}</b></span>`,
  }));
  return html`<div class="stack-sm">
    <div class="row between wrap"><h4 style="margin:0">Saldo previsto no fim do mês</h4><${Legend} series=${series} /></div>
    <${Bars} rows=${rows} series=${series} initial=${rows.length - 1} />
    <p class="xs muted">Começa no saldo de hoje e segue os lançamentos e recorrências já previstos. Quitando, sai o desembolso no mês da quitação
      e deixam de sair as parcelas cobertas.</p>
  </div>`;
}

// ------------------------------------------------------------ alívio natural e ordem
function NaturalRelief({ data }) {
  const rows = data.schedule.map((x) => ({ label: f.monthAbbr(x.month), title: f.monthLabel(x.month), values: [x.total] }));
  if (!rows.some((r) => n(r.values[0]))) return null;
  return html`<div class="card stack-sm">
    <div class="card-head"><h3>Quando o caixa alivia sozinho</h3></div>
    <p class="small muted" style="margin:0">Parcelas que saem em cada mês, sem quitar nada. A cada contrato que termina, a barra desce.</p>
    <${Bars} rows=${rows} series=${[{ name: "Parcelas", cls: "b" }]} initial=${0} />
    ${data.reliefs.length ? html`<div class="list">${data.reliefs.map((r) => html`<${Item} key=${r.id} icon="check" tone="pos" title=${r.name}
      desc=${`última parcela em ${f.dmy(r.last)}`} end=${html`<span class="money pos">+${f.money(r.amount)}/mês</span>`} endSub=${`a partir de ${f.monthShort(r.from_month)}`} />`)}</div>` : null}
  </div>`;
}

function PayFirst({ data }) {
  const [order, setOrder] = useState("avalanche");
  const byId = Object.fromEntries(data.loans.map((l) => [l.id, l]));
  const ranked = (data[order] || []).map((id) => byId[id]).filter(Boolean);
  return html`<div class="card">
    <div class="card-head wrap"><h3>Qual quitar primeiro</h3>
      <${Seg} value=${order} onChange=${setOrder} options=${[["avalanche", "Maior juro"], ["relief", "Mais alívio"], ["snowball", "Menor saldo"]]} /></div>
    <p class="small muted" style="margin:0 0 8px">${{
      avalanche: "Quitar primeiro o de maior taxa é o que mais economiza juros.",
      relief: "Quitar primeiro o que libera mais parcela para cada real usado é o que mais sobra no caixa todo mês.",
      snowball: "Quitar primeiro o de menor saldo encerra um contrato mais rápido.",
    }[order]}</p>
    ${ranked.length ? html`<ol class="stack-sm" style="margin:0;padding-left:20px">${ranked.map((l) => html`<li><b>${l.name}</b> <span class="muted small">· ${
      order === "relief" ? `libera ${f.money((n(l.installment) / (n(l.balance) || 1)) * 1000)}/mês para cada R$ 1.000 usados`
        : order === "snowball" ? `saldo ${f.money(l.balance)}` : `${rate(l.rate)} a.m. · saldo ${f.money(l.balance)}`}</span></li>`)}</ol>`
      : html`<p class="small muted">Informe a taxa ou o valor recebido dos contratos para comparar os juros.</p>`}
  </div>`;
}

// ------------------------------------------------------------ detalhe: contrato, simular e registrar quitação
const openLoan = (l) => openSheet((close) => html`<${LoanSheet} l=${l} close=${close} />`, { wide: true });

function LoanSheet({ l, close }) {
  const [on, setOn] = useState(l.next_due && l.next_due > f.today() ? l.next_due : f.today());
  const [sim, setSim] = useState(null);
  const [account, setAccount] = useState(l.account_id);
  const [paid, setPaid] = useState(false);
  useEffect(() => {
    setSim(null);
    if (on && l.active) api.get(`/api/loans/${l.id}/payoff${qs({ on })}`, { quiet: true }).then(setSim).catch(() => setSim({ error: true }));
  }, [on]);
  const register = async () => {
    if (!(await confirm({ title: "Registrar quitação", ok: "Registrar",
      message: `As ${sim.installments} parcelas a partir de ${f.dmy(on)} saem e entra um pagamento único de ${f.money(sim.value)}.` }))) return;
    await api.post(`/api/loans/${l.id}/payoff`, { date: on, account_id: account, paid: paid && on <= f.today() });
    toast("Quitação registrada");
    changed();
    close(true);
  };
  const remove = async () => {
    if (!(await confirm({ title: `Excluir ${l.name}?`, danger: true, ok: "Excluir",
      message: "O contrato e todas as parcelas (inclusive as pagas) serão excluídos. Para encerrar sem apagar o histórico, registre a quitação." }))) return;
    await api.del(`/api/loans/${l.id}`);
    toast("Contrato excluído");
    changed();
    close(true);
  };
  const both = l.monthly_rate && l.implied_rate && Math.abs(l.monthly_rate - l.implied_rate) >= 0.01;
  return html`<${Sheet} title=${l.name} close=${close} foot=${html`
    <button class="btn danger" onClick=${remove}><${Icon} name="trash" />Excluir</button>
    <button class="btn" onClick=${() => { close(); openLoanForm(l); }}><${Icon} name="edit" />Editar</button>
    <a class="btn" href=${`#/lancamentos?period=tudo&series_id=${l.series_id}`} onClick=${() => close()}>Ver parcelas</a>`}>
    <div class="stack">
      <dl class="kv">
        <dt>Tipo</dt><dd>${f.LOAN_KIND[l.loan_kind]}${l.creditor ? ` · ${l.creditor}` : ""}</dd>
        <dt>Parcela</dt><dd>${f.money(l.installment)}</dd>
        <dt>Taxa</dt><dd>${l.rate ? `${rate(l.rate)} ao mês · ${rate(l.annual_rate)} ao ano` : "não informada"}${l.rate_source === "valor recebido" ? html`<div class="xs muted">custo efetivo pelo valor recebido</div>` : null}</dd>
        ${both ? html`<dt>Custo efetivo (valor recebido)</dt><dd>${rate(l.implied_rate)} ao mês</dd>` : null}
        ${l.principal ? html`<dt>Valor recebido</dt><dd>${f.money(l.principal)}${l.contracted_on ? ` em ${f.dmy(l.contracted_on)}` : ""}</dd>` : null}
        ${l.total_cost ? html`<dt>Custo total do contrato</dt><dd>${f.money(l.total_cost)}${l.total_interest ? html`<div class="xs muted">${f.money(l.total_interest)} de juros e encargos</div>` : null}</dd>` : null}
        <dt>Parcelas pagas</dt><dd>${l.paid}${l.total ? ` de ${l.total}` : ""}</dd>
        ${l.remaining !== null && l.remaining !== undefined ? html`<dt>Faltam</dt><dd>${l.remaining} parcelas · ${f.money(l.total_left)}</dd>` : null}
        ${l.overdue ? html`<dt>Atrasadas</dt><dd class="neg">${l.overdue}</dd>` : null}
        <dt>Para quitar hoje</dt><dd><b>${f.money(l.balance)}</b></dd>
        ${Number(l.interest_left) ? html`<dt>Juros embutidos no que falta</dt><dd>${f.money(l.interest_left)}</dd>` : null}
        ${l.end_date ? html`<dt>Última parcela</dt><dd>${f.dmy(l.end_date)}</dd>` : null}
      </dl>
      ${l.payoff ? html`<div class=${`alert ${l.payoff.paid ? "info" : ""}`}><${Icon} name="check" /><span class="grow">Quitação de ${f.money(l.payoff.amount)} em ${f.dmy(l.payoff.date)}${l.payoff.paid ? " (paga)" : " (programada)"}</span></div>` : null}
      ${l.active ? html`<div class="card flat stack-sm">
        <h3>Simular quitação</h3>
        <div class="two form">
          <${Field} label="Data"><input type="date" value=${on} min=${f.today()} onInput=${(e) => e.target.value && setOn(e.target.value)} /><//>
          <${Field} label="Sai da conta"><${AccountSelect} which="pay" value=${account} onChange=${setAccount} /><//>
        </div>
        ${!sim ? html`<${Loading} />` : sim.error ? html`<p class="small neg">Não foi possível simular.</p>` : html`<div class="stack-sm">
          <div class="row between"><span>Valor para quitar</span><b class="money" style="font-size:20px">${f.money(sim.value)}</b></div>
          <div class="row between small muted"><span>${sim.installments} parcelas somariam</span><span class="money">${f.money(sim.total_left)}</span></div>
          ${sim.has_rate ? html`<div class="row between small"><span>Economia</span><b class="money pos">${f.money(sim.savings)}</b></div>`
            : html`<p class="small warn">Sem a taxa, o valor é a soma das parcelas. Informe a taxa ou o valor recebido para calcular o desconto.</p>`}
          ${Number(sim.relief) ? html`<div class="row between small"><span>Alívio no caixa</span><b class="money pos">+${f.money(sim.relief)}/mês a partir de ${f.monthShort(sim.relief_from)}</b></div>` : null}
          ${sim.before ? html`<p class="small muted">Até a data ainda ${sim.before === 1 ? "sai" : "saem"} ${f.plural(sim.before, "parcela", "parcelas")} (${f.money(sim.before_total)}).</p>` : null}
          ${on <= f.today() ? html`<${Switch} checked=${paid} onChange=${setPaid} label="Já paguei" />` : null}
          <${AsyncButton} cls="btn primary" onClick=${register}>Registrar quitação<//>
        </div>`}
      </div>` : null}
    </div><//>`;
}

// ------------------------------------------------------------ cadastro
export const openLoanForm = (l = null) => openSheet((close) => html`<${LoanForm} l=${l} close=${close} />`);

const decimal = (v) => (v === "" || v === null || v === undefined ? null : Number(String(v).replace(",", ".")));

function LoanForm({ l, close }) {
  const [v, setV] = useState(l ? {
    name: l.name, loan_kind: l.loan_kind, creditor: l.creditor || "", installment: Number(l.installment), monthly_rate: l.monthly_rate ?? "",
    principal: l.principal ? Number(l.principal) : null, contracted_on: l.contracted_on || "",
    account_id: l.account_id, category_id: l.category_id, notes: l.notes || "",
  } : { name: "", loan_kind: "consignado", creditor: "", installment: null, monthly_rate: "", principal: null, contracted_on: "", first_due: "", total: "",
    paid_count: "", mode: "prazo", balance: null, account_id: null, category_id: null, notes: "" });
  const put = (p) => setV((s) => ({ ...s, ...p }));
  const save = async () => {
    const body = { name: v.name.trim(), loan_kind: v.loan_kind, creditor: v.creditor.trim() || null, installment: v.installment,
      monthly_rate: decimal(v.monthly_rate), principal: v.principal || null, contracted_on: v.contracted_on || null, account_id: v.account_id,
      category_id: v.category_id, notes: v.notes.trim() || null };
    if (!body.name) return toast("Informe o nome");
    if (!body.installment) return toast("Informe o valor da parcela");
    if (body.monthly_rate !== null && !Number.isFinite(body.monthly_rate)) return toast("Taxa inválida");
    if (!l) {
      body.first_due = v.first_due || null;
      if (v.mode === "prazo") Object.assign(body, { total: v.total ? Number(v.total) : null, paid_count: v.paid_count === "" ? null : Number(v.paid_count) || 0 });
      else body.balance = v.balance;
    }
    if (l) await api.put(`/api/loans/${l.id}`, body);
    else await api.post("/api/loans", body);
    toast(l ? "Contrato salvo" : "Contrato cadastrado: as parcelas já estão nos lançamentos");
    changed();
    close(true);
  };
  return html`<${Sheet} title=${l ? "Editar contrato" : "Novo consignado"} close=${close} foot=${html`<${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <div class="form">
      <${Field} label="Nome"><input value=${v.name} maxlength="255" placeholder="Ex.: Consignado banco" onInput=${(e) => put({ name: e.target.value })} /><//>
      <div class="two form">
        <${Field} label="Tipo"><select value=${v.loan_kind} onChange=${(e) => put({ loan_kind: e.target.value })}>
          ${Object.entries(f.LOAN_KIND).map(([k, label]) => html`<option value=${k}>${label}</option>`)}</select><//>
        <${Field} label="Banco ou credor"><input value=${v.creditor} maxlength="255" onInput=${(e) => put({ creditor: e.target.value })} /><//>
      </div>
      <div class="two form">
        <${Field} label="Parcela"><${MoneyInput} value=${v.installment} onInput=${(installment) => put({ installment })} /><//>
        <${Field} label="Taxa (% ao mês)" hint="Está no contrato. Se não souber, informe o valor recebido"><input type="text" inputmode="decimal" value=${v.monthly_rate}
          placeholder="Ex.: 1,8" onInput=${(e) => put({ monthly_rate: e.target.value })} /><//>
      </div>
      <div class="two form">
        <${Field} label="Valor recebido" hint="O que caiu na conta: dá o custo efetivo, com IOF e tarifas"><${MoneyInput} value=${v.principal} onInput=${(principal) => put({ principal })} /><//>
        <${Field} label="Recebido em"><input type="date" value=${v.contracted_on} onInput=${(e) => put({ contracted_on: e.target.value })} /><//>
      </div>
      ${!l ? html`
        <${Field} label="Vencimento da 1ª parcela"><input type="date" value=${v.first_due} onInput=${(e) => put({ first_due: e.target.value })} /><//>
        <${Seg} value=${v.mode} onChange=${(mode) => put({ mode })} options=${[["prazo", "Sei o nº de parcelas"], ["saldo", "Sei só o saldo devedor"]]} />
        ${v.mode === "prazo" ? html`<div class="two form">
            <${Field} label="Total de parcelas"><input type="number" min="1" max="480" inputmode="numeric" value=${v.total} onInput=${(e) => put({ total: e.target.value })} /><//>
            <${Field} label="Já pagas" hint="Em branco: as que já venceram contam como pagas (sem mexer no saldo)"><input type="number" min="0" max="480" inputmode="numeric"
              value=${v.paid_count} placeholder="Automático" onInput=${(e) => put({ paid_count: e.target.value })} /><//>
          </div>` : html`<${Field} label="Saldo devedor hoje" hint="O app calcula quantas parcelas faltam com a taxa informada">
            <${MoneyInput} value=${v.balance} onInput=${(balance) => put({ balance })} /><//>`}` : null}
      <${Field} label="Parcelas saem da conta"><${AccountSelect} which="pay" value=${v.account_id} empty="Escolha" onChange=${(account_id) => put({ account_id })} /><//>
      <${Field} label="Categoria"><${CategorySelect} kind="despesa" value=${v.category_id} empty="Automática pelo tipo" onChange=${(category_id) => put({ category_id })} /><//>
      <${Field} label="Observação"><textarea value=${v.notes} maxlength="2000" onInput=${(e) => put({ notes: e.target.value })}></textarea><//>
      ${l ? html`<p class="small muted">Mudanças de valor, conta e categoria valem para as parcelas ainda não pagas.</p>` : null}
    </div><//>`;
}
