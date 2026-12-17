// Início: o saldo em destaque, atalhos, avisos (atrasos e orçamento a 75%), o que sobra no mês, metas, próximo passo,
// o mês contra os anteriores, contas e cartões e o que vence.
import { html, useState } from "../vendor/preact-htm.js";
import * as f from "../lib/format.js";
import { api } from "../lib/api.js";
import { changed, useData, useStore, withPerson } from "../lib/store.js";
import { Bars } from "../ui/charts.js";
import { BudgetAlert, Delta, Empty, ErrorBox, Icon, Item, KIND_ICON, Loading, Money, Progress, Ring } from "../ui/components.js";
import { TxRow } from "../ui/txlist.js";
import { openAccountForm } from "./accounts.js";
import { openEntry } from "./entry.js";
import { openAssistant } from "./assistant.js";
import { InsightCard } from "./insights.js";
import { openGoalForm } from "./planning.js";

/** Primeiros passos: o que falta para o app trabalhar por você. Some quando tudo está feito (ou ao ocultar). */
const STEPS = [
  ["conta", "Cadastre sua conta ou cartão", () => openAccountForm(), "wallet"],
  ["lancamento", "Lance ou importe seus gastos", () => openEntry(), "plus"],
  ["orcamento", "Defina um limite para uma categoria", () => { location.hash = "#/planejamento/orcamento"; }, "target"],
  ["meta", "Crie uma meta para guardar dinheiro", () => openGoalForm(), "flag"],
];
function FirstSteps({ profile }) {
  if (!profile || profile.ocultar_primeiros_passos) return null;
  const done = STEPS.filter(([k]) => profile.passos[k]).length;
  if (done === STEPS.length) return null;
  const hide = async () => { await api.put("/api/profile", { ocultar_primeiros_passos: true }); changed(); };
  return html`<div class="card first-steps">
    <div class="card-head"><div><h3>Primeiros passos</h3><span class="small muted">${done} de ${STEPS.length} feitos</span></div>
      <button class="link" onClick=${hide}>Ocultar</button></div>
    <${Progress} value=${done} max=${STEPS.length} tone="pos" />
    <div class="steps" style="margin-top:8px">${STEPS.map(([k, label, run]) => (profile.passos[k]
      ? html`<div class="step done" key=${k}><span class="tick"><${Icon} name="check" /></span><span class="label">${label}</span></div>`
      : html`<button class="step" key=${k} onClick=${run}><span class="tick"></span><span class="label">${label}</span><${Icon} name="right" /></button>`))}</div>
  </div>`;
}

/** Os dois insights mais fortes do mês, em frases simples (o resto fica em Relatórios > Visão geral). */
function HomeInsights({ person }) {
  const { data } = useData(withPerson("/api/reports/insights?period=mes", person));
  const list = (data?.insights || []).filter((i) => i.kind !== "vazio" && i.kind !== "maior_gasto").slice(0, 2);
  const { status } = useStore();
  if (!list.length) return null;
  return html`<div class="card">
    <div class="card-head"><h3>Insights do mês</h3><a class="see-all" href="#/relatorios">Ver todos<${Icon} name="right" /></a></div>
    <div class="insights">${list.map((i) => html`<${InsightCard} key=${i.kind} i=${i} data=${data} compact=${true} />`)}</div>
    ${status?.ai ? html`<button class="ask-row" onClick=${() => openAssistant()}><${Icon} name="chat" /><span class="grow">Tem uma dúvida sobre o seu dinheiro? Pergunte ao assistente</span><${Icon} name="right" /></button>` : null}
  </div>`;
}

const HIDE_KEY = "financi-ocultar-valores";
const DISMISS_KEY = "financi-alertas-dispensados";
const readLocal = (k, fallback) => { try { return JSON.parse(localStorage.getItem(k)) ?? fallback; } catch { return fallback; } };
const writeLocal = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* navegação privada */ } };

export function Home() {
  const { person, accounts, profile } = useStore();
  const { data: d, error } = useData(withPerson("/api/dashboard", person));
  const { data: goals } = useData("/api/goals");
  if (error && !d) return html`<${ErrorBox} error=${error} />`;
  if (!d) return html`<${Loading} />`;
  if (!accounts.length) return html`<${Welcome} />`;

  const m = d.mes;
  const c = d.comparacao;
  const overdueInvoices = (d.faturas_proximas || []).filter((i) => i.status === "vencida");
  const activeGoals = (goals || []).filter((g) => g.active);
  return html`<div class="stack home">
    <div class="grid cols-2 top-grid">
      <${Hero} d=${d} />
      <div class="stack">
        <div class="quick">
          <button onClick=${() => openEntry()}><span class="circle"><${Icon} name="plus" /></span>Lançar</button>
          <a href="#/planejamento/orcamento"><span class="circle"><${Icon} name="target" /></span>Orçamento</a>
          <button onClick=${() => openGoalForm()}><span class="circle"><${Icon} name="flag" /></span>Meta</button>
          <a href="#/aprender"><span class="circle"><${Icon} name="book" /></span>Aprender</a>
        </div>
        <${NextStep} d=${d} goals=${goals} overdueInvoices=${overdueInvoices} profile=${profile} />
      </div>
    </div>
    <${FirstSteps} profile=${profile} />
    <${Notices} d=${d} overdueInvoices=${overdueInvoices} />
    <${HomeInsights} person=${person} />

    <div class="grid cols-2">
      <${BudgetCard} b=${d.orcamento} today=${d.today} />
      <div class="card">
        <div class="card-head"><h3>Previsto no fim do mês</h3><a class="see-all" href="#/planejamento">Mês a mês<${Icon} name="right" /></a></div>
        <div class="big-num money" style="font-size:34px">${f.money(d.previsto_fim_mes)}</div>
        <dl class="kv" style="margin-top:12px">
          <dt>Saldo hoje</dt><dd class="money">${f.money(d.saldo)}</dd>
          ${Number(d.a_receber) ? html`<dt>A receber</dt><dd class="money pos">+ ${f.money(d.a_receber)}</dd>` : null}
          ${Number(d.a_pagar) ? html`<dt>A pagar</dt><dd class="money">− ${f.money(d.a_pagar)}</dd>` : null}
          ${Number(d.faturas) ? html`<dt>Faturas</dt><dd class="money">− ${f.money(d.faturas)}</dd>` : null}
          ${Number(d.orcamento_restante) ? html`<dt>Orçamento ainda livre</dt><dd class="money">− ${f.money(d.orcamento_restante)}</dd>` : null}
        </dl>
      </div>
    </div>

    ${activeGoals.length ? html`<div class="card">
      <div class="card-head"><h3>Metas</h3><a class="see-all" href="#/planejamento/metas">Ver todas<${Icon} name="right" /></a></div>
      <div class="goal-strip">${activeGoals.slice(0, 3).map((g) => html`<a class="goal-mini" key=${g.id} href=${`#/planejamento/metas/${g.id}`}>
        <${Ring} value=${Number(g.progress)} max=${Number(g.target)} size=${64} stroke=${7} />
        <span class="main"><b class="ellipsis">${g.name}</b><span class="money">${f.money(g.progress)} <span class="muted">de ${f.money(g.target)}</span></span>
          <span class="xs muted">${g.missing > 0 ? (g.monthly_needed ? `${f.money(g.monthly_needed)}/mês até ${f.monthShort(g.target_date)}` : `faltam ${f.money(g.missing)}`) : "meta atingida"}</span></span>
      </a>`)}</div></div>` : null}

    <div class="grid cols-2">
      <div class="card">
        <div class="card-head"><h3>${cap(f.monthLabel(d.month))}</h3><a class="see-all" href="#/relatorios">Relatórios<${Icon} name="right" /></a></div>
        <div class="stats">
          <div class="stat"><div class="label">Receitas</div><div class="value money">${f.money(m.receitas)}</div><${Delta} now=${m.receitas} before=${c.anterior.receitas} /></div>
          <div class="stat"><div class="label">Despesas</div><div class="value money">${f.money(m.despesas)}</div><${Delta} now=${m.despesas} before=${c.anterior.despesas} inverse /></div>
          <div class="stat"><div class="label">Resultado</div><div class=${`value money ${m.resultado < 0 ? "neg" : ""}`}>${f.money(m.resultado)}</div>
            <span class="small muted">antes ${f.money(c.anterior.resultado)}</span></div>
        </div>
        <div style="margin-top:12px"><${Bars} series=${[{ name: "Receitas", cls: "a" }, { name: "Despesas", cls: "b" }]} height=${160}
          rows=${fromFirst(d.historico).map((h) => ({ label: f.monthAbbr(h.month), title: f.monthLabel(h.month), values: [h.receitas, h.despesas],
            extra: html`<span>Resultado: <b class=${`money ${h.resultado < 0 ? "neg" : "pos"}`}>${f.money(h.resultado)}</b></span>` }))} /></div>
        <${Pace} c=${c} m=${m} />
      </div>
      <div class="card">
        <div class="card-head"><div><h3>Para onde foi</h3><span class="xs muted">variação até hoje contra o mesmo ponto do mês passado</span></div>
          <a class="see-all" href="#/relatorios?view=categorias">Categorias<${Icon} name="right" /></a></div>
        ${d.categorias.length ? d.categorias.map((r) => html`<div class="catbar">
            <span class="ellipsis">${r.name}</span><span class="row nowrap"><${Delta} now=${r.to_date} before=${r.previous} inverse /><b class="money">${f.money(r.total)}</b></span>
            <${Progress} value=${r.total} max=${d.categorias[0].total} tone="goal" /></div>`)
          : html`<${Empty} icon="chart">Sem despesas neste mês.<//>`}
      </div>
    </div>

    <div class="grid cols-2">
      <div class="card">
        <div class="card-head"><h3>Contas e cartões</h3><a class="see-all" href="#/contas">Ver todas<${Icon} name="right" /></a></div>
        <div class="list">
          ${d.contas.map((a) => html`<${Item} key=${a.id} href=${`#/contas/conta/${a.id}`} icon=${KIND_ICON[a.kind]} title=${a.name}
            desc=${f.KIND_LABEL[a.kind]} end=${html`<${Money} value=${a.balance} cls=${a.balance < 0 ? "neg" : ""} />`} />`)}
          ${(d.cartoes || []).map((cc) => html`<${Item} key=${cc.account_id} href=${`#/contas/cartoes/${cc.account_id}`} icon="card" title=${cc.name}
            desc=${cc.current ? `Fatura ${f.monthShort(cc.current.month)} · fecha ${f.dm(cc.current.closing_date)}` : "Cartão"}
            end=${html`<${Money} value=${cc.current?.total ?? 0} />`} endSub=${cc.limit ? `disponível ${f.money(cc.limit_available)}` : null} />`)}
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h3>Próximos vencimentos</h3><a class="see-all" href="#/lancamentos?status=pendente">Pendentes<${Icon} name="right" /></a></div>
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

/** Cartão escuro do saldo, com o que entrou e saiu no mês; o olho esconde os valores. */
function Hero({ d }) {
  const [hidden, setHidden] = useState(readLocal(HIDE_KEY, false));
  const toggle = () => { writeLocal(HIDE_KEY, !hidden); setHidden(!hidden); };
  return html`<div class=${`hero ${hidden ? "hidden-values" : ""}`}>
    <div class="hero-top"><span>Saldo em contas</span>
      <button onClick=${toggle} aria-label=${hidden ? "Mostrar valores" : "Esconder valores"} title=${hidden ? "Mostrar valores" : "Esconder valores"}>
        <${Icon} name=${hidden ? "eyeoff" : "eye"} /></button></div>
    <div class=${`hero-value money ${d.saldo < 0 ? "neg" : ""}`}>${f.money(d.saldo)}</div>
    <div class="hero-sub"><span>Disponível no mês: <b class="money">${f.money(d.disponivel)}</b></span>
      ${Number(d.investimentos) ? html`<span>+ <b class="money">${f.money(d.investimentos)}</b> investidos</span>` : null}</div>
    <div class="hero-pills">
      <a class="hero-pill" href="#/lancamentos?kind=receita"><span class="ic in"><${Icon} name="in" /></span>
        <span>Entrou no mês<b class="money">${f.money(d.mes.receitas)}</b></span></a>
      <a class="hero-pill" href="#/lancamentos?kind=despesa"><span class="ic out"><${Icon} name="out" /></span>
        <span>Saiu no mês<b class="money">${f.money(d.mes.despesas)}</b></span></a>
    </div>
  </div>`;
}

/** Avisos: atrasos, faturas vencidas, importados para revisar e categorias a partir de 75% do limite. */
function Notices({ d, overdueInvoices }) {
  const [dismissed, setDismissed] = useState(readLocal(DISMISS_KEY, []));
  const key = (a) => `${d.month.slice(0, 7)}:${a.category_id}:${a.over ? 1 : 0}`;
  const alerts = (d.alertas_orcamento || []).filter((a) => !dismissed.includes(key(a)));
  const dismiss = (a) => {
    const month = d.month.slice(0, 7);
    const next = [...dismissed.filter((k) => k.startsWith(month)), key(a)]; // só guarda os do mês atual
    writeLocal(DISMISS_KEY, next);
    setDismissed(next);
  };
  if (!d.atrasados && !d.revisar && !overdueInvoices.length && !alerts.length) return null;
  return html`<div class="notices">
    ${d.atrasados ? html`<a class="alert" href="#/lancamentos?status=atrasado"><${Icon} name="clock" />
      <span class="grow">${f.plural(d.atrasados, "lançamento atrasado", "lançamentos atrasados")}</span><${Icon} name="right" /></a>` : null}
    ${overdueInvoices.length ? html`<a class="alert" href=${overdueInvoices.length === 1 ? `#/contas/cartoes/${overdueInvoices[0].account_id}?fatura=${overdueInvoices[0].invoice_id}` : "#/contas/cartoes"}>
      <${Icon} name="card" /><span class="grow">${overdueInvoices.length === 1 ? `Fatura ${overdueInvoices[0].card} de ${f.monthShort(overdueInvoices[0].month)} vencida`
        : `${overdueInvoices.length} faturas vencidas`}: <b class="money">${f.money(overdueInvoices.reduce((s, i) => s + Number(i.remaining), 0))}</b></span><${Icon} name="right" /></a>` : null}
    ${d.revisar ? html`<a class="alert info" href="#/lancamentos?review=1"><${Icon} name="tag" />
      <span class="grow">${f.plural(d.revisar, "lançamento importado para revisar", "lançamentos importados para revisar")}</span><${Icon} name="right" /></a>` : null}
    ${alerts.map((a) => html`<${BudgetAlert} key=${a.category_id} a=${a} onDismiss=${() => dismiss(a)} />`)}
  </div>`;
}

/** Um próximo passo de verdade, tirado dos dados: o que mais vale a pena fazer agora. */
function NextStep({ d, goals, overdueInvoices, profile }) {
  const step = (() => {
    const setup = profile && !profile.ocultar_primeiros_passos ? STEPS.find(([k]) => !profile.passos[k]) : null;
    if (d.atrasados) return { label: f.plural(d.atrasados, "lançamento atrasado para acertar", "lançamentos atrasados para acertar"), href: "#/lancamentos?status=atrasado", icon: "clock" };
    if (overdueInvoices.length) return { label: "Pagar a fatura vencida", href: `#/contas/cartoes/${overdueInvoices[0].account_id}?fatura=${overdueInvoices[0].invoice_id}`, icon: "card" };
    if (d.revisar) return { label: "Revisar as categorias dos importados", href: "#/lancamentos?review=1", icon: "tag" };
    if (setup) return { label: setup[1], run: setup[2], icon: setup[3] }; // o mesmo dos primeiros passos
    if (!d.orcamento?.limit) return { label: "Definir quanto gastar por categoria", href: "#/planejamento/orcamento", icon: "target" };
    const next = d.proximos[0];
    if (next) return { label: `${next.kind === "receita" ? "Receber" : "Pagar"} ${next.description} ${f.relative(next.date)}`, href: "#/lancamentos?status=pendente", icon: "calendar" };
    if (goals && !goals.some((g) => g.active)) return { label: "Criar uma meta para guardar dinheiro", run: () => openGoalForm(), icon: "flag" };
    const g = (goals || []).find((x) => x.active && x.missing > 0 && !x.account_id);
    if (g) return { label: `Guardar para ${g.name}${g.monthly_needed ? `: ${f.money(g.monthly_needed)} este mês` : ""}`, href: `#/planejamento/metas/${g.id}`, icon: "flag" };
    return { label: "Ver o mês a mês do ano", href: "#/planejamento", icon: "calendar" };
  })();
  const inner = html`<span class="ic"><${Icon} name=${step.icon} /></span>
    <span class="grow"><span class="overline">Próximo passo</span><b>${step.label}</b></span>
    <span class="go"><${Icon} name="right" /></span>`;
  return step.run
    ? html`<button class="card lime next-step" onClick=${step.run}>${inner}</button>`
    : html`<a class="card lime next-step" href=${step.href}>${inner}</a>`;
}

function BudgetCard({ b, today }) {
  if (!b || !b.limit) {
    return html`<div class="card"><div class="card-head"><h3>Orçamento restante</h3></div>
      <${Empty} icon="target" title="Sem orçamento">Defina limites por categoria para acompanhar os gastos do mês.
        <div style="margin-top:12px"><a class="btn sm primary" href="#/planejamento/orcamento">Definir orçamento</a></div><//></div>`;
  }
  const left = b.limit - b.spent_budgeted;
  const days = Math.max(1, Math.round((f.parse(f.monthEnd(today)) - f.parse(today)) / 86400000) + 1);
  return html`<div class="card"><div class="card-head"><h3>Orçamento restante</h3><a class="see-all" href="#/planejamento/orcamento">Abrir<${Icon} name="right" /></a></div>
    <div class="stack-sm">
      <div class="row between"><span class=${`big-num money ${left < 0 ? "neg" : ""}`} style="font-size:34px">${f.money(Math.abs(left))}</span>
        <span class="small muted">${left < 0 ? "acima do limite" : `livres · ${f.plural(days, "dia", "dias")}`}</span></div>
      <${Progress} value=${b.spent_budgeted} max=${b.limit} />
      <div class="row between small muted"><span>Gasto ${f.money(b.spent_budgeted)}</span><span>Limite ${f.money(b.limit)}</span></div>
      ${b.over.length ? html`<span class="small neg">Acima do limite: ${b.over.join(", ")}</span>` : left > 0 ? html`<span class="small muted">Dá ${f.money(left / days)} por dia até o fim do mês.</span>` : null}
      ${b.unbudgeted ? html`<span class="small muted">${f.money(b.unbudgeted)} em categorias sem limite.</span>` : null}
    </div></div>`;
}

function Pace({ c, m }) {
  const pace = c.gasto_mesmo_periodo_anterior ? c.gasto_ate_hoje - c.gasto_mesmo_periodo_anterior : null;
  return html`<div class="stack-sm small muted" style="margin-top:12px">
    ${pace !== null ? html`<span>Gasto até hoje: <b class="money">${f.money(c.gasto_ate_hoje)}</b>,${" "}
      <span class=${pace > 0 ? "warn" : "pos"}>${f.money(Math.abs(pace))} ${pace > 0 ? "a mais" : "a menos"}</span> que no mesmo período do mês passado.</span>` : null}
    <span>Média de despesas dos últimos 3 meses: <b class="money">${f.money(c.media_3m.despesas)}</b>.</span>
    ${m.despesas > m.despesas_pagas ? html`<span>Já pago: <b class="money">${f.money(m.despesas_pagas)}</b> de ${f.money(m.despesas)} em despesas.</span>` : null}
  </div>`;
}

function Welcome() {
  return html`<div class="stack" style="max-width:640px">
    <div class="card lime stack-sm"><span class="overline">Primeiros passos</span><h2>Bem-vindo ao Financi</h2>
      <p>Comece cadastrando onde está o seu dinheiro. O resto o app calcula.</p></div>
    <div class="card"><div class="list">
      <${Item} icon="bank" title="Cadastrar uma conta" desc="Conta corrente, poupança, carteira ou investimento" onClick=${() => openAccountForm({ kind: "corrente" })} />
      <${Item} icon="card" title="Cadastrar um cartão" desc="Com limite, fechamento e vencimento da fatura" onClick=${() => openAccountForm({ kind: "cartao" })} />
      <${Item} icon="upload" title="Importar extrato ou fatura (OFX ou CSV)" desc="Do banco ou do cartão: os lançamentos vêm categorizados" href="#/ajustes/importar" />
      <${Item} icon="plus" title="Lançar uma despesa ou receita" onClick=${() => openEntry()} />
    </div></div></div>`;
}

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

/** Os meses a partir do primeiro com movimento (antes disso o gráfico só teria barras vazias). */
function fromFirst(rows) {
  const i = rows.findIndex((h) => Number(h.receitas) || Number(h.despesas));
  return i > 0 ? rows.slice(i) : rows;
}
