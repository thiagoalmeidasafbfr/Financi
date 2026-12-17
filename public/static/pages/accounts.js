// Contas e carteira: saldo de cada conta, extrato, transferência e cadastro (contas e cartões usam o mesmo formulário).
import { html, useState } from "../vendor/preact-htm.js";
import { api, qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { go } from "../lib/router.js";
import { changed, getState, liquidKinds, openSheet, personName, toast, useData, useStore, withPerson } from "../lib/store.js";
import {
  AccountSelect, AsyncButton, Empty, ErrorBox, Field, Icon, Item, KIND_ICON, Kpi, Loading, Money, MoneyInput, MonthNav, Sheet, Tabs, confirm,
} from "../ui/components.js";
import { TxGroups } from "../ui/txlist.js";
import { openEntry } from "./entry.js";

export const AREA_TABS = [["#/contas", "Contas e carteira"], ["#/contas/cartoes", "Cartões"], ["#/contas/emprestimos", "Empréstimos"]];

export function AccountsList() {
  const { person } = useStore();
  const [archived, setArchived] = useState(false);
  const { data, error } = useData(withPerson("/api/accounts", person));
  const { data: old } = useData(archived ? "/api/accounts?archived=true" : null);
  if (error && !data) return html`<${ErrorBox} error=${error} />`;
  if (!data) return html`<${Loading} />`;
  const list = data.filter((a) => a.kind !== "cartao");
  const liquid = list.filter((a) => liquidKinds.has(a.kind));
  const invest = list.filter((a) => a.kind === "investimento");
  const sum = (l) => l.reduce((s, a) => s + Number(a.balance), 0);
  const groups = [["Contas", list.filter((a) => a.kind === "corrente" || a.kind === "poupanca")], ["Dinheiro", list.filter((a) => a.kind === "dinheiro")], ["Investimentos", invest]];
  return html`<div class="stack">
    <${Tabs} items=${AREA_TABS} current="#/contas" />
    <div class="card"><div class="kpis">
      <${Kpi} big label="Saldo em contas" value=${sum(liquid)} tone=${sum(liquid) < 0 ? "neg" : ""} sub=${f.plural(liquid.length, "conta", "contas")} />
      <${Kpi} label="Investimentos" value=${sum(invest)} />
      <div class="row" style="align-items:flex-end;justify-content:flex-end">
        <button class="btn" onClick=${() => openEntry({ defaults: { kind: "transferencia" } })}><${Icon} name="transfer" />Transferir</button>
        <button class="btn primary" onClick=${() => openAccountForm({ kind: "corrente" })}><${Icon} name="plus" />Nova conta</button>
      </div>
    </div></div>
    ${!list.length ? html`<div class="card"><${Empty} icon="bank" title="Nenhuma conta">Cadastre sua conta corrente, poupança ou a carteira (dinheiro).<//></div>` : null}
    ${groups.filter(([, l]) => l.length).map(([title, l]) => html`<div class="card">
      <div class="card-head"><h3>${title}</h3><span class="money muted small">${f.money(sum(l))}</span></div>
      <div class="list">${l.map((a) => html`<${Item} key=${a.id} href=${`#/contas/conta/${a.id}`} icon=${KIND_ICON[a.kind]} title=${a.name}
        desc=${[a.institution, a.owner_id ? personName(a.owner_id) : null, f.KIND_LABEL[a.kind]].filter(Boolean).join(" · ")}
        end=${html`<${Money} value=${a.balance} cls=${a.balance < 0 ? "neg" : ""} />`} />`)}</div></div>`)}
    <div class="row"><button class="link" onClick=${() => setArchived(!archived)}>${archived ? "Esconder arquivadas" : "Ver contas arquivadas"}</button></div>
    ${archived ? html`<div class="card"><div class="card-head"><h3>Arquivadas</h3></div>
      ${!old ? html`<${Loading} />` : !old.length ? html`<p class="muted small">Nenhuma conta arquivada.</p>` : html`<div class="list">
        ${old.map((a) => html`<${Item} key=${a.id} href=${a.kind === "cartao" ? `#/contas/cartoes/${a.id}` : `#/contas/conta/${a.id}`} icon=${KIND_ICON[a.kind]}
          title=${a.name} desc=${f.KIND_LABEL[a.kind]} end=${html`<${Money} value=${a.balance} />`} />`)}</div>`}</div>` : null}
  </div>`;
}

export function AccountDetail({ id, route }) {
  const month = route.query.month ? `${route.query.month}-01` : f.monthStart(f.today());
  const { data: accs } = useData("/api/accounts");
  const { data: old } = useData(accs && !accs.some((a) => a.id === id) ? "/api/accounts?archived=true" : null);
  const acc = accs?.find((a) => a.id === id) || old?.find((a) => a.id === id);
  const { data, error } = useData(`/api/transactions${qs({ account_id: id, start: month, end: f.monthEnd(month) })}`);
  if (!acc) return accs && old ? html`<${Empty} title="Conta não encontrada" />` : html`<${Loading} />`;
  if (acc.kind === "cartao") { go(`/contas/cartoes/${id}`, {}, { replace: true }); return null; }
  return html`<div class="stack">
    <div class="card">
      <div class="row between" style="align-items:flex-start">
        <div class="stack-sm"><span class="muted small">${[f.KIND_LABEL[acc.kind], acc.institution, acc.owner_id ? personName(acc.owner_id) : null].filter(Boolean).join(" · ")}${acc.active ? "" : " · arquivada"}</span>
          <span class=${`money ${acc.balance < 0 ? "neg" : ""}`} style="font-size:30px;font-weight:650">${f.money(acc.balance)}</span>
          <span class="xs muted">saldo com o que já foi pago ou recebido</span></div>
        <div class="row">
          <button class="btn" onClick=${() => openAccountForm(acc)}><${Icon} name="edit" />Editar</button>
          <button class="btn" onClick=${() => openEntry({ defaults: { kind: "transferencia", account_id: acc.id } })}><${Icon} name="transfer" />Transferir</button>
          <button class="btn primary" onClick=${() => openEntry({ defaults: { account_id: acc.id } })}><${Icon} name="plus" />Lançar</button>
        </div>
      </div>
    </div>
    <div class="toolbar"><${MonthNav} month=${month} onChange=${(m) => go(`/contas/conta/${id}`, { month: m.slice(0, 7) }, { replace: true })} />
      <span class="grow"></span><a class="link" href=${`#/ajustes/importar?conta=${id}`}>Importar extrato</a>
      <a class="link" href=${`#/lancamentos?account_id=${id}`}>Abrir em Lançamentos</a></div>
    ${data?.totals ? html`<div class="card tight"><div class="stats" style="padding:8px 0">
      <div class="stat"><div class="label">Entradas</div><div class="value money pos">${f.money(data.totals.receitas)}</div></div>
      <div class="stat"><div class="label">Saídas</div><div class="value money">${f.money(data.totals.despesas)}</div></div>
      ${data.totals.pendente ? html`<div class="stat"><div class="label">Pendente</div><div class="value money warn">${f.signed(data.totals.pendente)}</div></div>` : null}
      <div class="stat"><div class="label">Lançamentos</div><div class="value">${data.count}</div></div></div></div>` : null}
    <div class="card">${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : data.items.length
      ? html`<${TxGroups} items=${data.items} showAccount=${false} />` : html`<${Empty} icon="list">Nenhum lançamento neste mês.<//>`}</div>
    <p class="xs muted">Receitas e despesas do mês, sem contar transferências.</p>
  </div>`;
}

// ------------------------------------------------------------ cadastro de conta ou cartão
export const openAccountForm = (acc) => openSheet((close) => html`<${AccountForm} acc=${acc?.id ? acc : null} kind=${acc?.kind || "corrente"} close=${close} />`);

function AccountForm({ acc, kind, close }) {
  const { people } = getState();
  const [v, setV] = useState(acc ? {
    name: acc.name, kind: acc.kind, institution: acc.institution || "", owner_id: acc.owner_id, opening_balance: Number(acc.opening_balance),
    credit_limit: acc.credit_limit ?? null, closing_day: acc.closing_day ?? "", due_day: acc.due_day ?? "", payment_account_id: acc.payment_account_id ?? null,
  } : { name: "", kind, institution: "", owner_id: null, opening_balance: 0, credit_limit: null, closing_day: "", due_day: "", payment_account_id: null });
  const put = (p) => setV((s) => ({ ...s, ...p }));
  const card = v.kind === "cartao";
  const locked = acc && acc.transactions > 0;

  async function save() {
    if (!v.name.trim()) return toast("Dê um nome à conta");
    const body = { name: v.name.trim(), kind: v.kind, institution: v.institution.trim() || null, owner_id: v.owner_id };
    if (card) Object.assign(body, { credit_limit: v.credit_limit, closing_day: v.closing_day ? Number(v.closing_day) : null,
      due_day: v.due_day ? Number(v.due_day) : null, payment_account_id: v.payment_account_id });
    else body.opening_balance = v.opening_balance ?? 0;
    const r = acc ? await api.put(`/api/accounts/${acc.id}`, body) : await api.post("/api/accounts", body);
    toast(acc ? "Conta salva" : card ? "Cartão cadastrado" : "Conta cadastrada");
    changed();
    close(r);
  }
  async function archive() {
    await api.put(`/api/accounts/${acc.id}`, { active: !acc.active });
    toast(acc.active ? "Conta arquivada: some das listas, o histórico fica" : "Conta reativada");
    changed();
    close(true);
  }
  async function remove() {
    const ok = await confirm({ title: `Excluir ${acc.name}?`, danger: true, ok: "Excluir tudo",
      message: acc.transactions ? `Os ${acc.transactions} lançamentos desta conta também serão excluídos. Para guardar o histórico, arquive em vez de excluir.` : "A conta será excluída." });
    if (!ok) return;
    await api.del(`/api/accounts/${acc.id}`);
    toast("Conta excluída");
    changed();
    close(true);
    go(card ? "/contas/cartoes" : "/contas");
  }

  return html`<${Sheet} title=${acc ? `Editar ${card ? "cartão" : "conta"}` : card ? "Novo cartão" : "Nova conta"} close=${close} foot=${html`
    ${acc ? html`<button class="btn danger" onClick=${remove}>Excluir</button><${AsyncButton} onClick=${archive}>${acc.active ? "Arquivar" : "Reativar"}<//>` : null}
    <${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <div class="form">
      <${Field} label="Nome"><input value=${v.name} maxlength="255" placeholder=${card ? "Ex.: Nubank" : "Ex.: Itaú"} onInput=${(e) => put({ name: e.target.value })} /><//>
      <div class="two form">
        <${Field} label="Tipo" hint=${locked ? "Conta com lançamentos não vira cartão (nem o contrário)" : null}>
          <select value=${v.kind} onChange=${(e) => put({ kind: e.target.value })}>
            ${Object.entries(f.KIND_LABEL).filter(([k]) => !locked || (k === "cartao") === (acc.kind === "cartao"))
              .map(([k, label]) => html`<option value=${k}>${label}</option>`)}</select><//>
        <${Field} label="Banco ou instituição"><input value=${v.institution} maxlength="255" onInput=${(e) => put({ institution: e.target.value })} /><//>
      </div>
      ${people.length ? html`<${Field} label="Titular"><select value=${v.owner_id ?? ""} onChange=${(e) => put({ owner_id: e.target.value ? Number(e.target.value) : null })}>
          <option value="">Conjunta</option>${people.map((p) => html`<option value=${p.id}>${p.name}</option>`)}</select><//>` : null}
      ${card ? html`
        <${Field} label="Limite"><${MoneyInput} value=${v.credit_limit} onInput=${(credit_limit) => put({ credit_limit })} /><//>
        <div class="two form">
          <${Field} label="Dia do fechamento" hint="Compras até este dia entram na fatura do mês"><input type="number" min="1" max="31" inputmode="numeric"
            value=${v.closing_day} onInput=${(e) => put({ closing_day: e.target.value })} /><//>
          <${Field} label="Dia do vencimento"><input type="number" min="1" max="31" inputmode="numeric" value=${v.due_day} onInput=${(e) => put({ due_day: e.target.value })} /><//>
        </div>
        <${Field} label="Fatura paga pela conta"><${AccountSelect} which="pay" value=${v.payment_account_id} empty="Escolher na hora" onChange=${(payment_account_id) => put({ payment_account_id })} /><//>
        ${acc ? html`<p class="small muted">Mudar o fechamento recalcula as faturas ainda não pagas.</p>` : null}`
      : html`<${Field} label="Saldo inicial" hint="Saldo antes do primeiro lançamento cadastrado. Negativo: use o sinal de menos.">
          <input type="text" inputmode="decimal" value=${f.moneyInput(v.opening_balance).replace(/^/, v.opening_balance < 0 ? "-" : "")}
            onChange=${(e) => put({ opening_balance: f.parseMoney(e.target.value.replace("-", "")) * (e.target.value.trim().startsWith("-") ? -1 : 1) || 0 })} /><//>`}
    </div><//>`;
}
