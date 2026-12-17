// Empréstimos: parcelas, saldo devedor (valor presente), quitação simulada e registrada, e a ordem sugerida para quitar.
import { html, useEffect, useState } from "../vendor/preact-htm.js";
import { api, qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { changed, openSheet, toast, useData, useStore, withPerson } from "../lib/store.js";
import {
  AccountSelect, AsyncButton, Badge, CategorySelect, Empty, ErrorBox, Field, Icon, Kpi, Loading, MoneyInput, Progress, Seg, Sheet, Switch, Tabs, confirm,
} from "../ui/components.js";
import { LessonHint } from "../ui/lessonhint.js";
import { AREA_TABS } from "./accounts.js";

export function Loans() {
  const { person } = useStore();
  const { data, error } = useData(withPerson("/api/loans", person));
  const [order, setOrder] = useState("avalanche");
  if (error && !data) return html`<${ErrorBox} error=${error} />`;
  if (!data) return html`<${Loading} />`;
  const active = data.loans.filter((l) => l.active);
  const done = data.loans.filter((l) => !l.active);
  const byId = Object.fromEntries(data.loans.map((l) => [l.id, l]));
  const ranked = (data[order] || []).map((id) => byId[id]).filter(Boolean);
  return html`<div class="stack">
    <${Tabs} items=${AREA_TABS} current="#/contas/emprestimos" />
    <div class="card"><div class="kpis">
      <${Kpi} big label="Saldo devedor" value=${data.balance} sub="quanto custaria quitar tudo hoje (juros futuros descontados)" />
      <${Kpi} label="Parcelas por mês" value=${data.monthly} />
      <div class="row" style="align-items:flex-end;justify-content:flex-end">
        <button class="btn primary" onClick=${() => openLoanForm()}><${Icon} name="plus" />Novo empréstimo</button></div>
    </div></div>
    ${!data.loans.length ? html`<div class="card"><${Empty} icon="loan" title="Nenhum empréstimo">Cadastre empréstimos, consignados, financiamentos e acordos:
      as parcelas entram nos lançamentos e o app calcula o saldo devedor e quanto custa quitar.<//></div>` : null}
    ${active.length ? html`<div class="card"><div class="list">${active.map((l) => html`<${LoanRow} key=${l.id} l=${l} />`)}</div></div>` : null}
    ${ranked.length > 1 ? html`<div class="card">
      <div class="card-head"><h3>Ordem sugerida para quitar</h3>
        <${Seg} value=${order} onChange=${setOrder} options=${[["avalanche", "Maior juro"], ["snowball", "Menor saldo"]]} /></div>
      <p class="small muted" style="margin-bottom:8px">${order === "avalanche" ? "Quitar primeiro o de maior juro economiza mais dinheiro." : "Quitar primeiro o menor saldo libera parcelas mais rápido."}</p>
      <ol class="stack-sm" style="margin:0;padding-left:20px">${ranked.map((l) => html`<li><b>${l.name}</b> <span class="muted small">· ${f.number(l.monthly_rate)}% a.m. · saldo ${f.money(l.balance)}</span></li>`)}</ol>
    </div>` : null}
    ${done.length ? html`<div class="card"><div class="card-head"><h3>Encerrados</h3></div><div class="list">${done.map((l) => html`<${LoanRow} key=${l.id} l=${l} />`)}</div></div>` : null}
    <${LessonHint} id="avalanche-ou-bola-de-neve" why="Qual dívida pagar primeiro" />
  </div>`;
}

function LoanRow({ l }) {
  const total = l.total || l.paid + (l.remaining || 0);
  return html`<button type="button" class="item" onClick=${() => openLoan(l)}>
    <span class="dot"><${Icon} name="loan" /></span>
    <span class="main"><span class="title">${l.name}</span>
      <span class="desc">${[f.LOAN_KIND[l.loan_kind], l.creditor, l.monthly_rate ? `${f.number(l.monthly_rate)}% a.m.` : null].filter(Boolean).join(" · ")}</span>
      ${total ? html`<span style="margin-top:6px;max-width:320px"><${Progress} value=${l.paid} max=${total} tone="pos" /></span>` : null}
      <span class="xs muted" style="margin-top:2px">${total ? `${l.paid} de ${total} parcelas pagas` : `${l.paid} parcelas pagas`}${l.next_due ? ` · próxima ${f.dm(l.next_due)}` : ""}${l.end_date ? ` · termina ${f.monthShort(l.end_date)}` : ""}</span></span>
    <span class="end"><b class="money">${f.money(l.balance)}</b><span class="xs muted">${f.money(l.installment)}/mês</span>
      ${l.overdue ? html`<${Badge} tone="neg">${l.overdue} atrasada${l.overdue > 1 ? "s" : ""}<//>` : l.payoff ? html`<${Badge} tone="pos">quitação ${f.dm(l.payoff.date)}<//>` : null}</span>
  </button>`;
}

// ------------------------------------------------------------ detalhe: simular e registrar quitação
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
      message: `As ${sim.installments} parcelas pendentes saem e entra um pagamento único de ${f.money(sim.value)} em ${f.dmy(on)}.` }))) return;
    await api.post(`/api/loans/${l.id}/payoff`, { date: on, account_id: account, paid: paid && on <= f.today() });
    toast("Quitação registrada");
    changed();
    close(true);
  };
  const remove = async () => {
    if (!(await confirm({ title: `Excluir ${l.name}?`, danger: true, ok: "Excluir",
      message: "O empréstimo e todas as parcelas (inclusive as pagas) serão excluídos. Para encerrar sem apagar o histórico, registre a quitação." }))) return;
    await api.del(`/api/loans/${l.id}`);
    toast("Empréstimo excluído");
    changed();
    close(true);
  };
  return html`<${Sheet} title=${l.name} close=${close} foot=${html`
    <button class="btn danger" onClick=${remove}><${Icon} name="trash" />Excluir</button>
    <button class="btn" onClick=${() => { close(); openLoanForm(l); }}><${Icon} name="edit" />Editar</button>
    <a class="btn" href=${`#/lancamentos?period=tudo&series_id=${l.series_id}`} onClick=${() => close()}>Ver parcelas</a>`}>
    <div class="stack">
      <dl class="kv">
        <dt>Tipo</dt><dd>${f.LOAN_KIND[l.loan_kind]}${l.creditor ? ` · ${l.creditor}` : ""}</dd>
        <dt>Parcela</dt><dd>${f.money(l.installment)}</dd>
        <dt>Juros</dt><dd>${l.monthly_rate ? `${f.number(l.monthly_rate)}% ao mês` : "não informado"}</dd>
        <dt>Parcelas pagas</dt><dd>${l.paid}${l.total ? ` de ${l.total}` : ""}</dd>
        ${l.remaining !== null && l.remaining !== undefined ? html`<dt>Faltam</dt><dd>${l.remaining} parcelas · ${f.money(l.total_left)}</dd>` : null}
        ${l.overdue ? html`<dt>Atrasadas</dt><dd class="neg">${l.overdue}</dd>` : null}
        <dt>Saldo devedor hoje</dt><dd><b>${f.money(l.balance)}</b></dd>
        ${Number(l.interest_left) ? html`<dt>Juros embutidos no que falta</dt><dd>${f.money(l.interest_left)}</dd>` : null}
        ${l.end_date ? html`<dt>Última parcela</dt><dd>${f.dmy(l.end_date)}</dd>` : null}
      </dl>
      ${l.payoff ? html`<div class=${`alert ${l.payoff.paid ? "info" : ""}`}><${Icon} name="check" /><span class="grow">Quitação de ${f.money(l.payoff.amount)} em ${f.dmy(l.payoff.date)}${l.payoff.paid ? " (paga)" : " (programada)"}</span></div>` : null}
      ${l.active ? html`<div class="card flat stack-sm">
        <h3>Simular quitação</h3>
        <div class="two form" style="display:grid;grid-template-columns:1fr 1fr;gap:12px">
          <${Field} label="Data"><input type="date" value=${on} min=${f.today()} onInput=${(e) => e.target.value && setOn(e.target.value)} /><//>
          <${Field} label="Sai da conta"><${AccountSelect} which="pay" value=${account} onChange=${setAccount} /><//>
        </div>
        ${!sim ? html`<${Loading} />` : sim.error ? html`<p class="small neg">Não foi possível simular.</p>` : html`<div class="stack-sm">
          <div class="row between"><span>Valor para quitar</span><b class="money" style="font-size:20px">${f.money(sim.value)}</b></div>
          <div class="row between small muted"><span>${sim.installments} parcelas somariam</span><span class="money">${f.money(sim.total_left)}</span></div>
          ${sim.has_rate ? html`<div class="row between small"><span>Economia</span><b class="money pos">${f.money(sim.savings)}</b></div>`
            : html`<p class="small warn">Sem juros informados o valor é a soma das parcelas. Informe os juros para calcular o desconto.</p>`}
          ${on <= f.today() ? html`<${Switch} checked=${paid} onChange=${setPaid} label="Já paguei" />` : null}
          <${AsyncButton} cls="btn primary" onClick=${register}>Registrar quitação<//>
        </div>`}
      </div>` : null}
    </div><//>`;
}

// ------------------------------------------------------------ cadastro
export const openLoanForm = (l = null) => openSheet((close) => html`<${LoanForm} l=${l} close=${close} />`);

function LoanForm({ l, close }) {
  const [v, setV] = useState(l ? {
    name: l.name, loan_kind: l.loan_kind, creditor: l.creditor || "", installment: Number(l.installment), monthly_rate: l.monthly_rate ?? "",
    account_id: l.account_id, category_id: l.category_id, notes: l.notes || "",
  } : { name: "", loan_kind: "emprestimo", creditor: "", installment: null, monthly_rate: "", first_due: "", total: "", paid_count: 0,
    mode: "prazo", balance: null, account_id: null, category_id: null, notes: "" });
  const put = (p) => setV((s) => ({ ...s, ...p }));
  const save = async () => {
    const body = { name: v.name.trim(), loan_kind: v.loan_kind, creditor: v.creditor.trim() || null, installment: v.installment,
      monthly_rate: v.monthly_rate === "" ? null : Number(String(v.monthly_rate).replace(",", ".")), account_id: v.account_id,
      category_id: v.category_id, notes: v.notes.trim() || null };
    if (!body.name) return toast("Informe o nome");
    if (!body.installment) return toast("Informe o valor da parcela");
    if (!l) {
      body.first_due = v.first_due || null;
      if (v.mode === "prazo") Object.assign(body, { total: v.total ? Number(v.total) : null, paid_count: Number(v.paid_count) || 0 });
      else body.balance = v.balance;
    }
    if (l) await api.put(`/api/loans/${l.id}`, body);
    else await api.post("/api/loans", body);
    toast(l ? "Empréstimo salvo" : "Empréstimo cadastrado: as parcelas já estão nos lançamentos");
    changed();
    close(true);
  };
  return html`<${Sheet} title=${l ? "Editar empréstimo" : "Novo empréstimo"} close=${close} foot=${html`<${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <div class="form">
      <${Field} label="Nome"><input value=${v.name} maxlength="255" placeholder="Ex.: Consignado banco" onInput=${(e) => put({ name: e.target.value })} /><//>
      <div class="two form">
        <${Field} label="Tipo"><select value=${v.loan_kind} onChange=${(e) => put({ loan_kind: e.target.value })}>
          ${Object.entries(f.LOAN_KIND).map(([k, label]) => html`<option value=${k}>${label}</option>`)}</select><//>
        <${Field} label="Credor"><input value=${v.creditor} maxlength="255" onInput=${(e) => put({ creditor: e.target.value })} /><//>
      </div>
      <div class="two form">
        <${Field} label="Parcela"><${MoneyInput} value=${v.installment} onInput=${(installment) => put({ installment })} /><//>
        <${Field} label="Juros (% ao mês)" hint="Para calcular o saldo devedor e a quitação"><input type="text" inputmode="decimal" value=${v.monthly_rate}
          placeholder="Ex.: 1,8" onInput=${(e) => put({ monthly_rate: e.target.value })} /><//>
      </div>
      ${!l ? html`
        <${Field} label="Vencimento da 1ª parcela"><input type="date" value=${v.first_due} onInput=${(e) => put({ first_due: e.target.value })} /><//>
        <${Seg} value=${v.mode} onChange=${(mode) => put({ mode })} options=${[["prazo", "Sei o nº de parcelas"], ["saldo", "Sei só o saldo devedor"]]} />
        ${v.mode === "prazo" ? html`<div class="two form">
            <${Field} label="Total de parcelas"><input type="number" min="1" max="480" inputmode="numeric" value=${v.total} onInput=${(e) => put({ total: e.target.value })} /><//>
            <${Field} label="Já pagas" hint="Ficam registradas como pagas, sem mexer no saldo atual"><input type="number" min="0" max="480" inputmode="numeric" value=${v.paid_count} onInput=${(e) => put({ paid_count: e.target.value })} /><//>
          </div>` : html`<${Field} label="Saldo devedor hoje" hint="O app calcula quantas parcelas faltam com os juros informados">
            <${MoneyInput} value=${v.balance} onInput=${(balance) => put({ balance })} /><//>`}` : null}
      <${Field} label="Parcelas saem da conta"><${AccountSelect} which="pay" value=${v.account_id} empty="Escolha" onChange=${(account_id) => put({ account_id })} /><//>
      <${Field} label="Categoria"><${CategorySelect} kind="despesa" value=${v.category_id} empty="Automática pelo tipo" onChange=${(category_id) => put({ category_id })} /><//>
      <${Field} label="Observação"><textarea value=${v.notes} maxlength="2000" onInput=${(e) => put({ notes: e.target.value })}></textarea><//>
      ${l ? html`<p class="small muted">Mudanças de valor, conta e categoria valem para as parcelas ainda não pagas.</p>` : null}
    </div><//>`;
}

