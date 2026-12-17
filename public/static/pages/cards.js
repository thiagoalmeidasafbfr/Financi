// Cartões: limite, fatura atual, faturas a pagar e o histórico de faturas com as compras de cada uma.
import { html, useState } from "../vendor/preact-htm.js";
import { api } from "../lib/api.js";
import * as f from "../lib/format.js";
import { go } from "../lib/router.js";
import { changed, getState, openSheet, personName, toast, useData, useStore, withPerson } from "../lib/store.js";
import {
  AccountSelect, AsyncButton, Badge, Empty, ErrorBox, Field, Icon, Loading, MoneyInput, Progress, Sheet, Switch, Tabs,
} from "../ui/components.js";
import { LessonHint } from "../ui/lessonhint.js";
import { TxGroups } from "../ui/txlist.js";
import { AREA_TABS, openAccountForm } from "./accounts.js";
import { openEntry } from "./entry.js";

const StatusTag = ({ status }) => { const [label, tone] = f.INVOICE_STATUS[status] || [status, ""]; return html`<${Badge} tone=${tone}>${label}<//>`; };

export function CardsList() {
  const { person } = useStore();
  const { data, error } = useData(withPerson("/api/cards", person));
  if (error && !data) return html`<${ErrorBox} error=${error} />`;
  if (!data) return html`<${Loading} />`;
  const owed = data.reduce((s, c) => s + c.to_pay.reduce((a, i) => a + Number(i.remaining), 0), 0);
  return html`<div class="stack">
    <${Tabs} items=${AREA_TABS} current="#/contas/cartoes" />
    <div class="row between">
      <span class="muted small">${owed ? html`Faturas fechadas a pagar: <b class="money neg">${f.money(owed)}</b>` : "Nenhuma fatura fechada a pagar."}</span>
      <button class="btn primary" onClick=${() => openAccountForm({ kind: "cartao" })}><${Icon} name="plus" />Novo cartão</button>
    </div>
    ${!data.length ? html`<div class="card"><${Empty} icon="card" title="Nenhum cartão">Cadastre o cartão com limite, dia de fechamento e de vencimento:
      as compras vão sozinhas para a fatura certa.<//></div>` : null}
    <div class="grid cols-2">${data.map((c) => html`<${CardTile} key=${c.account_id} c=${c} />`)}</div>
    <${LessonHint} id=${owed ? "rotativo-e-minimo" : "fatura-do-cartao"} />
  </div>`;
}

function CardTile({ c }) {
  const cur = c.current;
  return html`<div class="card card-tile">
    <div class="row between nowrap">
      <a href=${`#/contas/cartoes/${c.account_id}`} class="row nowrap" style="color:inherit;min-width:0"><span class="dot accent"><${Icon} name="card" /></span>
        <span class="stack-sm" style="gap:0;min-width:0"><b class="ellipsis">${c.name}</b><span class="xs muted">${[c.institution, c.owner_id ? personName(c.owner_id) : null, `fecha dia ${c.closing_day}, vence dia ${c.due_day}`].filter(Boolean).join(" · ")}</span></span></a>
      <button class="icon-btn" aria-label="Nova compra" title="Nova compra" onClick=${() => openEntry({ defaults: { account_id: c.account_id } })}><${Icon} name="plus" /></button>
    </div>
    <a href=${`#/contas/cartoes/${c.account_id}?fatura=${cur.id || ""}`} style="color:inherit" class="stack-sm">
      <span class="small muted">Fatura de ${f.monthName(cur.month)} · fecha ${f.dm(cur.closing_date)} · vence ${f.dm(cur.due_date)}</span>
      <span class="money" style="font-size:24px;font-weight:650">${f.money(cur.total)}</span>
    </a>
    ${c.limit !== null && c.limit !== undefined ? html`<div class="stack-sm">
      <${Progress} value=${Number(c.limit_used)} max=${Number(c.limit)} />
      <div class="row between xs muted"><span>Usado ${f.money(c.limit_used)}</span><span>Disponível <b class=${c.limit_available < 0 ? "neg" : ""}>${f.money(c.limit_available)}</b> de ${f.money(c.limit)}</span></div>
    </div>` : null}
    ${c.to_pay.map((i) => html`<div class="row between nowrap" key=${i.id}>
      <span class="small"><${StatusTag} status=${i.status} /> ${f.monthShort(i.month)} · vence ${f.dm(i.due_date)}</span>
      <span class="row nowrap"><b class="money">${f.money(i.remaining)}</b><button class="btn sm primary" onClick=${() => openPayInvoice(i, c)}>Pagar</button></span></div>`)}
    ${c.upcoming.length ? html`<div class="xs muted">Próximas: ${c.upcoming.slice(0, 4).map((i) => `${f.monthAbbr(i.month)} ${f.money(i.total)}`).join(" · ")}</div>` : null}
  </div>`;
}

export function CardDetail({ id, route }) {
  const { data: cardsData } = useData("/api/cards");
  const { data: invoices, error } = useData(`/api/cards/${id}/invoices`);
  const c = cardsData?.find((x) => x.account_id === id);
  const wanted = Number(route.query.fatura) || null;
  const pickDefault = () => {
    if (!invoices?.length) return null;
    if (wanted && invoices.some((i) => i.id === wanted)) return wanted;
    const owed = invoices.filter((i) => i.status === "vencida" || i.status === "fechada").at(-1);
    return (c?.current?.id) || owed?.id || invoices[0].id;
  };
  const iid = pickDefault();
  const { data: inv } = useData(iid ? `/api/invoices/${iid}` : null);
  if (error && !invoices) return html`<${ErrorBox} error=${error} />`;
  if (!invoices || !cardsData) return html`<${Loading} />`;
  const acc = getState().accounts.find((a) => a.id === id);
  const select = (fid) => go(`/contas/cartoes/${id}`, { fatura: fid }, { replace: true });
  const list = invoices.filter((i) => Number(i.total) !== 0 || Number(i.paid) !== 0 || i.id === iid);
  return html`<div class="stack">
    <div class="card"><div class="row between" style="align-items:flex-start">
      <div class="stack-sm"><span class="muted small">Cartão de crédito${c ? ` · fecha dia ${c.closing_day}, vence dia ${c.due_day}` : ""}</span>
        ${c?.limit !== null && c?.limit !== undefined ? html`<span>Limite disponível <b class="money">${f.money(c.limit_available)}</b> <span class="muted">de ${f.money(c.limit)}</span></span>
          <div style="width:min(320px,70vw)"><${Progress} value=${Number(c.limit_used)} max=${Number(c.limit)} /></div>` : null}</div>
      <div class="row">
        ${acc ? html`<button class="btn" onClick=${() => openAccountForm(acc)}><${Icon} name="edit" />Editar</button>` : null}
        <button class="btn primary" onClick=${() => openEntry({ defaults: { account_id: id } })}><${Icon} name="plus" />Nova compra</button>
      </div></div></div>

    ${list.length ? html`<div class="months-strip">${list.slice().reverse().map((i) => html`<button key=${i.id} class=${`chip ${i.id === iid ? "on" : ""}`}
      onClick=${() => select(i.id)}>${f.monthShort(i.month)}${i.status === "vencida" ? " ⚠" : i.status === "paga" ? " ✓" : ""}</button>`)}</div>` : null}

    ${!iid ? html`<div class="card"><${Empty} icon="card" title="Nenhuma fatura">As compras deste cartão aparecem aqui, separadas por fatura.<//></div>`
      : !inv ? html`<${Loading} />` : html`<${InvoiceView} inv=${inv} card=${c} />`}
  </div>`;
}

function InvoiceView({ inv, card }) {
  const remaining = Number(inv.remaining);
  return html`<div class="stack">
    <div class="card">
      <div class="card-head"><h3>Fatura de ${f.monthLabel(inv.month)}</h3><${StatusTag} status=${inv.status} /></div>
      <div class="row between" style="align-items:flex-end">
        <dl class="kv" style="min-width:240px">
          <dt>Fecha em</dt><dd>${f.dmy(inv.closing_date)}</dd>
          <dt>Vence em</dt><dd>${f.dmy(inv.due_date)}</dd>
          <dt>Total</dt><dd><b>${f.money(inv.total)}</b></dd>
          <dt>Pago</dt><dd>${f.money(inv.paid)}</dd>
          ${Number(inv.scheduled) ? html`<dt>Agendado</dt><dd>${f.money(inv.scheduled)}</dd>` : null}
          ${Number(inv.credit) ? html`<dt>Crédito</dt><dd class="pos">${f.money(inv.credit)}</dd>` : null}
          <dt>Falta pagar</dt><dd><b class=${remaining > 0 && inv.status === "vencida" ? "neg" : ""}>${f.money(Math.max(remaining, 0))}</b></dd>
        </dl>
        ${remaining > 0 ? html`<button class="btn primary" onClick=${() => openPayInvoice(inv, card)}>Pagar fatura</button>` : null}
      </div>
      ${inv.status === "aberta" ? html`<p class="xs muted" style="margin-top:12px">Fatura aberta: o total ainda pode mudar até o fechamento.</p>` : null}
    </div>
    <div class="card">${inv.items.length ? html`<${TxGroups} items=${inv.items} showAccount=${false} />` : html`<${Empty} icon="list">Nenhuma compra nesta fatura.<//>`}</div>
  </div>`;
}

export const openPayInvoice = (inv, card) => openSheet((close) => html`<${PayInvoice} inv=${inv} card=${card} close=${close} />`);

function PayInvoice({ inv, card, close }) {
  const [v, setV] = useState({ amount: Math.max(Number(inv.remaining), 0), account_id: card?.payment_account_id ?? null, date: f.today(), paid: true });
  const put = (p) => setV((s) => ({ ...s, ...p }));
  const save = async () => {
    if (!v.account_id) return toast("Escolha a conta de onde sai o pagamento");
    if (!v.amount) return toast("Informe o valor");
    await api.post(`/api/invoices/${inv.id}/pay`, { account_id: v.account_id, amount: v.amount, date: v.date, paid: v.paid });
    toast(v.paid ? "Pagamento registrado" : "Pagamento agendado");
    changed();
    close(true);
  };
  return html`<${Sheet} title=${`Pagar fatura de ${f.monthShort(inv.month)}`} close=${close}
    foot=${html`<${AsyncButton} cls="btn primary" onClick=${save}>${v.paid ? "Registrar pagamento" : "Agendar"}<//>`}>
    <div class="form">
      <${Field} label="Valor" hint=${`Falta pagar ${f.money(inv.remaining)}. Pode pagar só uma parte.`}><${MoneyInput} big value=${v.amount} onInput=${(amount) => put({ amount })} /><//>
      <${Field} label="Pago com a conta"><${AccountSelect} which="pay" value=${v.account_id} empty="Escolha" onChange=${(account_id) => put({ account_id })} /><//>
      <div class="two form">
        <${Field} label="Data"><input type="date" value=${v.date} onInput=${(e) => e.target.value && put({ date: e.target.value, paid: e.target.value <= f.today() })} /><//>
        <div class="field"><span>Situação</span><${Switch} checked=${v.paid} onChange=${(paid) => put({ paid })} label=${v.paid ? "Já paguei" : "Agendado"} /></div>
      </div>
      <p class="small muted">O pagamento é uma transferência da conta para o cartão: sai do saldo da conta e abate da fatura.</p>
    </div><//>`;
}

