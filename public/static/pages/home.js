// Início: a foto do mês — saldo, disponível e previsto; o mês contra os anteriores; contas, cartões e o que vence.
import { html } from "../vendor/preact-htm.js";
import * as f from "../lib/format.js";
import { useData, useStore, withPerson } from "../lib/store.js";
import { Bars } from "../ui/charts.js";
import { Delta, Empty, ErrorBox, Icon, Item, KIND_ICON, Kpi, Loading, Money, Progress } from "../ui/components.js";
import { TxRow } from "../ui/txlist.js";
import { openAccountForm } from "./accounts.js";
import { openEntry } from "./entry.js";

export function Home() {
  const { person, accounts } = useStore();
  const { data: d, error } = useData(withPerson("/api/dashboard", person));
  if (error && !d) return html`<${ErrorBox} error=${error} />`;
  if (!d) return html`<${Loading} />`;
  if (!accounts.length) return html`<${Welcome} />`;

  const m = d.mes;
  const c = d.comparacao;
  const pace = c.gasto_mesmo_periodo_anterior ? c.gasto_ate_hoje - c.gasto_mesmo_periodo_anterior : null;
  const card = (d.cartoes || []);
  const overdueInvoices = (d.faturas_proximas || []).filter((i) => i.status === "vencida");
  return html`<div class="stack">
    <div class="card"><div class="kpis">
      <${Kpi} big label="Saldo em contas" value=${d.saldo} tone=${d.saldo < 0 ? "neg" : ""}
        sub=${d.investimentos ? `+ ${f.money(d.investimentos)} em investimentos` : "corrente, poupança e dinheiro"} />
      <${Kpi} label="Disponível no mês" value=${d.disponivel} tone=${d.disponivel < 0 ? "neg" : ""}
        sub=${`depois de ${f.money(d.a_pagar + d.faturas)} a pagar até ${f.dm(f.monthEnd(d.today))}`} />
      <${Kpi} label="Previsto no fim do mês" value=${d.previsto_fim_mes} tone=${d.previsto_fim_mes < 0 ? "neg" : ""}
        sub=${[d.a_receber ? `+ ${f.money(d.a_receber)} a receber` : null, d.orcamento_restante ? `− ${f.money(d.orcamento_restante)} de orçamento` : null].filter(Boolean).join(" · ") || "com o que já está lançado"} />
    </div></div>

    ${d.atrasados || d.revisar || overdueInvoices.length ? html`<div class="stack-sm">
      ${d.atrasados ? html`<a class="alert neg" href="#/lancamentos?status=atrasado"><${Icon} name="alert" />
        <span class="grow">${f.plural(d.atrasados, "lançamento atrasado", "lançamentos atrasados")}</span><${Icon} name="right" /></a>` : null}
      ${overdueInvoices.length ? html`<a class="alert neg" href=${overdueInvoices.length === 1 ? `#/contas/cartoes/${overdueInvoices[0].account_id}?fatura=${overdueInvoices[0].invoice_id}` : "#/contas/cartoes"}>
        <${Icon} name="card" /><span class="grow">${overdueInvoices.length === 1 ? `Fatura ${overdueInvoices[0].card} de ${f.monthShort(overdueInvoices[0].month)} vencida`
          : `${overdueInvoices.length} faturas vencidas`}: ${f.money(overdueInvoices.reduce((s, i) => s + Number(i.remaining), 0))}</span><${Icon} name="right" /></a>` : null}
      ${d.revisar ? html`<a class="alert info" href="#/lancamentos?review=1"><${Icon} name="tag" />
        <span class="grow">${f.plural(d.revisar, "lançamento importado para revisar", "lançamentos importados para revisar")}</span><${Icon} name="right" /></a>` : null}
    </div>` : null}

    <div class="grid cols-2">
      <div class="card">
        <div class="card-head"><h3>${f.monthLabel(d.month)}</h3><a class="link" href="#/relatorios">Relatórios</a></div>
        <div class="stats">
          <div class="stat"><div class="label">Receitas</div><div class="value money pos">${f.money(m.receitas)}</div>
            <${Delta} now=${m.receitas} before=${c.anterior.receitas} /></div>
          <div class="stat"><div class="label">Despesas</div><div class="value money">${f.money(m.despesas)}</div>
            <${Delta} now=${m.despesas} before=${c.anterior.despesas} inverse /></div>
          <div class="stat"><div class="label">Resultado</div><div class=${`value money ${m.resultado < 0 ? "neg" : ""}`}>${f.money(m.resultado)}</div>
            <span class="small muted">mês passado ${f.money(c.anterior.resultado)}</span></div>
        </div>
        <div class="stack-sm small muted" style="margin-top:16px">
          ${pace !== null ? html`<span>Gasto até hoje: <b class="money">${f.money(c.gasto_ate_hoje)}</b>,${" "}
            <span class=${pace > 0 ? "neg" : "pos"}>${f.money(Math.abs(pace))} ${pace > 0 ? "a mais" : "a menos"}</span> que no mesmo período do mês passado.</span>` : null}
          <span>Média de despesas dos últimos 3 meses: <b class="money">${f.money(c.media_3m.despesas)}</b>.</span>
          ${m.despesas > m.despesas_pagas ? html`<span>Já pago: <b class="money">${f.money(m.despesas_pagas)}</b> de ${f.money(m.despesas)} em despesas.</span>` : null}
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h3>Receitas × despesas</h3></div>
        <${Bars} series=${[{ name: "Receitas", cls: "a" }, { name: "Despesas", cls: "b" }]}
          rows=${fromFirst(d.historico).map((h) => ({ label: f.monthAbbr(h.month), title: f.monthLabel(h.month), values: [h.receitas, h.despesas],
            extra: html`<span>Resultado: <b class=${`money ${h.resultado < 0 ? "neg" : "pos"}`}>${f.money(h.resultado)}</b></span>` }))} />
      </div>
    </div>

    <div class="grid cols-2">
      <div class="card">
        <div class="card-head"><h3>Despesas por categoria</h3><a class="link" href="#/relatorios?view=categorias">Ver todas</a></div>
        ${d.categorias.length ? d.categorias.map((r) => html`<div class="catbar">
            <span class="ellipsis">${r.name}</span><span class="row nowrap"><${Delta} now=${r.total} before=${r.previous} inverse /><b class="money">${f.money(r.total)}</b></span>
            <${Progress} value=${r.total} max=${d.categorias[0].total} tone="" /></div>`)
          : html`<${Empty} icon="chart">Sem despesas neste mês.<//>`}
      </div>
      <${BudgetCard} b=${d.orcamento} />
    </div>

    <div class="grid cols-2">
      <div class="card">
        <div class="card-head"><h3>Contas</h3><a class="link" href="#/contas">Ver contas</a></div>
        <div class="list">
          ${d.contas.map((a) => html`<${Item} key=${a.id} href=${`#/contas/conta/${a.id}`} icon=${KIND_ICON[a.kind]} title=${a.name}
            desc=${f.KIND_LABEL[a.kind]} end=${html`<${Money} value=${a.balance} cls=${a.balance < 0 ? "neg" : ""} />`} />`)}
          ${card.map((cc) => html`<${Item} key=${cc.account_id} href=${`#/contas/cartoes/${cc.account_id}`} icon="card" title=${cc.name}
            desc=${cc.current ? `Fatura ${f.monthShort(cc.current.month)} · fecha ${f.dm(cc.current.closing_date)}` : "Cartão"}
            end=${html`<${Money} value=${cc.current?.total ?? 0} />`} endSub=${cc.limit ? `disponível ${f.money(cc.limit_available)}` : null} />`)}
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h3>Próximos vencimentos</h3><a class="link" href="#/lancamentos?status=pendente">Pendentes</a></div>
        ${d.proximos.length || (d.faturas_proximas || []).length ? html`<div class="list">
            ${(d.faturas_proximas || []).filter((i) => i.status !== "vencida").map((i) => html`<${Item} key=${`i${i.invoice_id}`} icon="card"
              href=${`#/contas/cartoes/${i.account_id}?fatura=${i.invoice_id}`} title=${`Fatura ${i.card}`}
              desc=${`vence ${f.dm(i.due_date)} · ${f.relative(i.due_date)}`} end=${html`<${Money} value=${-i.remaining} />`} />`)}
            ${d.proximos.map((t) => html`<${TxRow} key=${t.id} t=${t} showDate />`)}
          </div>` : html`<${Empty} icon="check">Nada vencendo nos próximos 10 dias.<//>`}
      </div>
    </div>
  </div>`;
}

function BudgetCard({ b }) {
  if (!b || !b.limit) {
    return html`<div class="card"><div class="card-head"><h3>Orçamento</h3></div>
      <${Empty} icon="target" title="Sem orçamento">Defina limites por categoria para acompanhar os gastos do mês.
        <div style="margin-top:12px"><a class="btn sm" href="#/planejamento/orcamento">Definir orçamento</a></div><//></div>`;
  }
  const left = b.limit - b.spent_budgeted;
  return html`<div class="card"><div class="card-head"><h3>Orçamento do mês</h3><a class="link" href="#/planejamento/orcamento">Abrir</a></div>
    <div class="stack-sm">
      <div class="row between"><span class="money"><b>${f.money(b.spent_budgeted)}</b> <span class="muted">de ${f.money(b.limit)}</span></span>
        <span class=${`small ${left < 0 ? "neg" : "muted"}`}>${left < 0 ? `${f.money(-left)} acima` : `${f.money(left)} livres`}</span></div>
      <${Progress} value=${b.spent_budgeted} max=${b.limit} />
      ${b.over.length ? html`<span class="small neg">Acima do limite: ${b.over.join(", ")}</span>` : html`<span class="small muted">Todas as categorias dentro do limite.</span>`}
      ${b.unbudgeted ? html`<span class="small muted">${f.money(b.unbudgeted)} em categorias sem limite.</span>` : null}
    </div></div>`;
}

function Welcome() {
  return html`<div class="card stack" style="max-width:640px">
    <div><h2>Bem-vindo ao Financi</h2><p class="muted" style="margin-top:6px">Comece cadastrando onde está o seu dinheiro. O resto o app calcula.</p></div>
    <div class="list">
      <${Item} icon="bank" title="Cadastrar uma conta" desc="Conta corrente, poupança, carteira ou investimento" onClick=${() => openAccountForm({ kind: "corrente" })} />
      <${Item} icon="card" title="Cadastrar um cartão" desc="Com limite, fechamento e vencimento da fatura" onClick=${() => openAccountForm({ kind: "cartao" })} />
      <${Item} icon="upload" title="Importar extrato ou fatura (OFX ou CSV)" desc="Do banco ou do cartão: os lançamentos vêm categorizados" href="#/ajustes/importar" />
      <${Item} icon="plus" title="Lançar uma despesa ou receita" onClick=${() => openEntry()} />
    </div></div>`;
}

/** Os meses a partir do primeiro com movimento (antes disso o gráfico só teria barras vazias). */
function fromFirst(rows) {
  const i = rows.findIndex((h) => Number(h.receitas) || Number(h.despesas));
  return i > 0 ? rows.slice(i) : rows;
}
