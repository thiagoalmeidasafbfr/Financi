// Planejamento: orçamento por categoria, compromissos (recorrentes e parcelamentos) e metas. O Mês a mês fica em monthgrid.js.
import { html, useEffect, useState } from "../vendor/preact-htm.js";
import { api, qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { go } from "../lib/router.js";
import { accountName, changed, openSheet, toast, useData, useStore, withPerson } from "../lib/store.js";
import { Bars, Line } from "../ui/charts.js";
import {
  AccountSelect, AsyncButton, Badge, BudgetAlert, CategorySelect, Empty, ErrorBox, Field, Gauge, Icon, Item, Loading, MoneyInput, MonthNav, Progress, Ring,
  Seg, Sheet, Switch, Tabs, categoryLabel, confirm,
} from "../ui/components.js";
import { LessonHint } from "../ui/lessonhint.js";

export const PLAN_TABS = [["#/planejamento", "Mês a mês"], ["#/planejamento/orcamento", "Orçamento"], ["#/planejamento/compromissos", "Recorrentes e parcelas"], ["#/planejamento/metas", "Metas"]];

// ------------------------------------------------------------ orçamento
export function Budget({ route }) {
  const { person } = useStore();
  const month = route.query.month ? `${route.query.month}-01` : f.monthStart(f.today());
  const { data, error } = useData(withPerson(`/api/budgets${qs({ month })}`, person));
  const [open, setOpen] = useState(null);
  const [allFree, setAllFree] = useState(false);
  const nav = html`<div class="toolbar"><${MonthNav} month=${month} onChange=${(m) => go("/planejamento/orcamento", { month: m.slice(0, 7) }, { replace: true })} />
    <span class="grow"></span><button class="btn" onClick=${() => openSuggest(month)}><${Icon} name="sparkle" />Sugerir pela média</button></div>`;
  if (error && !data) return html`<div class="stack"><${Tabs} items=${PLAN_TABS} current="#/planejamento/orcamento" />${nav}<${ErrorBox} error=${error} /></div>`;
  if (!data) return html`<div class="stack"><${Tabs} items=${PLAN_TABS} current="#/planejamento/orcamento" />${nav}<${Loading} /></div>`;
  const t = data.totals;
  const pace = data.days ? data.elapsed / data.days : null;
  const budgeted = data.rows.filter((r) => r.limit !== null && r.limit !== undefined);
  const free = data.rows.filter((r) => r.limit === null || r.limit === undefined);
  const active = free.filter((r) => Number(r.spent) || Number(r.previous));
  const freeShown = allFree ? free : active;
  const left = t.limit - t.spent_budgeted;
  const current = month === f.monthStart(f.today());
  const daysLeft = current ? data.days - data.elapsed + 1 : data.elapsed ? 0 : data.days; // passado: 0; futuro: o mês todo
  const alerts = budgeted.filter((r) => Number(r.limit) > 0 && Number(r.spent) / Number(r.limit) >= 0.75)
    .map((r) => ({ category_id: r.category_id, name: r.name, spent: Number(r.spent), limit: Number(r.limit), left: Number(r.limit) - Number(r.spent),
      pct: Number(r.spent) / Number(r.limit), over: Number(r.spent) > Number(r.limit), days_left: Math.max(0, daysLeft) }))
    .sort((a, b) => b.pct - a.pct);
  return html`<div class="stack">
    <${Tabs} items=${PLAN_TABS} current="#/planejamento/orcamento" />
    ${nav}
    <div class="grid cols-2">
      <div class="card stack-sm" style="align-items:center;justify-content:center">
        <span class="overline" style="align-self:flex-start">Limite do mês</span>
        ${t.limit ? html`<${Gauge} value=${t.spent_budgeted} max=${t.limit}
          caption=${left < 0 ? html`<b class="neg">${f.money(-left)} acima do limite</b>` : html`restam <b>${f.money(left)}</b>${data.elapsed && daysLeft > 0 ? ` · ${f.money(left / daysLeft)} por dia` : ""}`} />`
          : html`<p class="muted small" style="padding:24px 0;text-align:center">Defina limites nas categorias abaixo para ver quanto do mês já foi.</p>`}
      </div>
      <div class="stack">
        <div class="tiles">
          <div class="tile lime"><div class="top">Planejado<span class="ic"><${Icon} name="target" /></span></div>
            <span class="val money">${f.money(t.limit)}</span><span class="xs">${f.plural(budgeted.length, "categoria com limite", "categorias com limite")}</span></div>
          <div class="tile purple"><div class="top">Gasto<span class="ic"><${Icon} name="out" /></span></div>
            <span class="val money">${f.money(t.spent_budgeted)}</span><span class="xs">${pace !== null && pace > 0 && pace < 1 ? `dia ${data.elapsed} de ${data.days}` : f.monthLabel(month)}</span></div>
        </div>
        <div class="card"><dl class="kv">
          <dt>Receitas do mês</dt><dd class="money">${f.money(data.income)}</dd>
          ${t.limit && data.income ? html`<dt>Limites sobre a receita</dt><dd>${f.pct(t.limit / data.income)}</dd>` : null}
          <dt>Gasto sem limite</dt><dd class="money">${f.money(t.unbudgeted)}</dd>
          ${t.uncategorized ? html`<dt>Sem categoria</dt><dd class="money">${f.money(t.uncategorized)}</dd>` : null}
        </dl></div>
      </div>
    </div>
    ${alerts.length ? html`<div class="stack-sm">${alerts.map((a) => html`<${BudgetAlert} key=${a.category_id} a=${a} here />`)}</div>` : null}
    ${!budgeted.length ? html`<div class="card"><${Empty} icon="target" title="Nenhum limite definido">Toque numa categoria abaixo para definir quanto pode gastar por mês,
      ou use “Sugerir pela média” para partir do que você gastou nos últimos 3 meses.<//></div>` : html`<div class="card"><div class="list">
      ${budgeted.map((r) => html`<${BudgetRow} key=${r.category_id} r=${r} month=${month} pace=${pace} open=${open === r.category_id} toggle=${() => setOpen(open === r.category_id ? null : r.category_id)} />`)}</div></div>`}
    ${free.length ? html`<div class="card"><div class="card-head"><h3>Sem limite</h3><span class="small muted">toque para definir</span></div><div class="list">
      ${freeShown.map((r) => html`<${Item} key=${r.category_id} title=${r.name} desc=${Number(r.previous) ? `mês passado ${f.money(r.previous)}` : null}
        end=${html`<span class="money">${f.money(r.spent)}</span>`} onClick=${() => openLimit(r, month)} />`)}</div>
      ${free.length > active.length ? html`<button class="link small" style="margin-top:10px" onClick=${() => setAllFree(!allFree)}>
        ${allFree ? "Mostrar só as que tiveram gasto" : `Mostrar mais ${f.plural(free.length - active.length, "categoria sem gasto", "categorias sem gasto")}`}</button>` : null}</div>` : null}
    <${LessonHint} id=${budgeted.length ? "regra-50-30-20" : "montar-orcamento"} />
  </div>`;
}

function BudgetRow({ r, month, pace, open, toggle }) {
  const over = r.spent > r.limit;
  return html`<div class="item" style="flex-direction:column;align-items:stretch;gap:8px">
    <div class="row between nowrap">
      <button class="link" style="color:inherit;font-weight:600;font-size:15px;text-align:left" onClick=${toggle}>${r.name} ${r.children.length ? html`<span class="muted xs">${open ? "▴" : "▾"}</span>` : null}</button>
      <button class="link" onClick=${() => openLimit(r, month)}><span class="money">${f.money(r.spent)}</span> <span class="muted">/ ${f.money(r.limit)}</span></button>
    </div>
    <${Progress} value=${Number(r.spent)} max=${Number(r.limit)} mark=${pace} />
    <div class="row between xs"><span class=${over ? "neg" : "muted"}>${over ? `${f.money(r.spent - r.limit)} acima` : `${f.money(r.remaining)} livres`}</span>
      <span class="muted">mês passado ${f.money(r.previous)}</span></div>
    ${open ? html`<div class="list" style="padding-left:12px">${r.children.map((k) => html`<${Item} key=${k.category_id} title=${k.name}
      desc=${k.limit ? `limite ${f.money(k.limit)}` : "sem limite próprio"} end=${html`<span class="money small">${f.money(k.spent)}</span>`}
      onClick=${() => openLimit(k, month)} />`)}</div>` : null}
  </div>`;
}

const openLimit = (r, month) => openSheet((close) => html`<${LimitForm} r=${r} month=${month} close=${close} />`);

function LimitForm({ r, month, close }) {
  const [amount, setAmount] = useState(r.limit ? Number(r.limit) : null);
  const [only, setOnly] = useState(false);
  const save = async (value = amount) => {
    if (only) await api.put("/api/budgets", { category_id: r.category_id, amount: value || 0, month });
    else {
      await api.put("/api/budgets", { category_id: r.category_id, amount: value || 0 });
      await api.put("/api/budgets", { category_id: r.category_id, amount: 0, month }); // o padrão passa a valer neste mês também
    }
    toast(value ? "Limite salvo" : "Limite removido");
    changed();
    close(true);
  };
  return html`<${Sheet} title=${`Limite: ${r.name}`} close=${close} foot=${html`
    ${r.limit ? html`<${AsyncButton} cls="btn danger" onClick=${() => save(0)}>Remover limite<//>` : null}
    <${AsyncButton} cls="btn primary" onClick=${() => save()}>Salvar<//>`}>
    <div class="form">
      <${Field} label="Quanto pode gastar por mês"><${MoneyInput} big autofocus value=${amount} onInput=${setAmount} /><//>
      <p class="small muted">Gasto em ${f.monthName(month)}: ${f.money(r.spent)} · mês passado: ${f.money(r.previous)}</p>
      <${Seg} full value=${only ? "mes" : "todos"} onChange=${(x) => setOnly(x === "mes")} options=${[["todos", "Todo mês"], ["mes", `Só em ${f.monthName(month)}`]]} />
      ${r.children?.length ? html`<p class="small muted">O limite vale para ${r.name} e as subcategorias juntas.</p>` : null}
    </div><//>`;
}

const openSuggest = (month) => openSheet((close) => html`<${Suggest} month=${month} close=${close} />`);

function Suggest({ month, close }) {
  const { person } = useStore();
  const { data } = useData(withPerson(`/api/budgets/suggest${qs({ month })}`, person));
  const [pick, setPick] = useState({});
  const rows = data || [];
  const chosen = rows.filter((r) => pick[r.category_id]?.on !== false);
  const value = (r) => pick[r.category_id]?.amount ?? Number(r.amount);
  const apply = async () => {
    for (const r of chosen) await api.put("/api/budgets", { category_id: r.category_id, amount: value(r) });
    toast(`${f.plural(chosen.length, "limite definido", "limites definidos")}`);
    changed();
    close(true);
  };
  return html`<${Sheet} title="Sugestão pela média" close=${close} foot=${html`<${AsyncButton} cls="btn primary" onClick=${apply}>Aplicar ${chosen.length}<//>`}>
    <p class="small muted" style="margin-bottom:12px">Média dos últimos 3 meses de cada categoria, arredondada. Ajuste ou desmarque antes de aplicar (vale para todo mês).</p>
    ${!data ? html`<${Loading} />` : !rows.length ? html`<${Empty}>Ainda não há gastos suficientes para sugerir.<//>` : html`<div class="list">
      ${rows.map((r) => html`<div class="item" key=${r.category_id}>
        <input type="checkbox" class="cb" checked=${pick[r.category_id]?.on !== false} onChange=${(e) => setPick({ ...pick, [r.category_id]: { ...pick[r.category_id], on: e.target.checked } })} />
        <span class="main"><span class="title">${r.name}</span></span>
        <span style="width:130px"><${MoneyInput} class="input" value=${value(r)} onInput=${(amount) => setPick({ ...pick, [r.category_id]: { ...pick[r.category_id], amount } })} /></span>
      </div>`)}</div>`}<//>`;
}

// ------------------------------------------------------------ recorrentes e parcelamentos
export function Commitments({ route }) {
  const { person } = useStore();
  const view = route.query.ver || "recorrente";
  const { data, error } = useData(withPerson("/api/commitments?months=12", person));
  const { data: list } = useData(withPerson(`/api/series${qs({ kind: view === "parcelado" ? "parcelado" : view === "recorrente" ? "recorrente" : null })}`, person));
  const series = (list || []).filter((s) => (view === "encerrados" ? !s.active : s.active));
  // os consignados têm a tela deles (com o alívio de cada contrato): aqui entram só num atalho
  const reliefs = (data?.reliefs || []).filter((r) => r.kind !== "emprestimo");
  const loanReliefs = (data?.reliefs || []).filter((r) => r.kind === "emprestimo");
  return html`<div class="stack">
    <${Tabs} items=${PLAN_TABS} current="#/planejamento/compromissos" />
    ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : html`<${CommitmentsChart} data=${data} />`}
    <div class="card">
      <div class="card-head"><${Seg} value=${view} onChange=${(ver) => go("/planejamento/compromissos", { ver }, { replace: true })}
        options=${[["recorrente", "Recorrentes"], ["parcelado", "Parcelamentos"], ["encerrados", "Encerrados"]]} /></div>
      ${!list ? html`<${Loading} />` : !series.length ? html`<${Empty} icon="repeat">${view === "parcelado" ? "Nenhum parcelamento em andamento. Ao lançar uma compra, escolha “Parcelar”."
        : view === "recorrente" ? "Nenhuma recorrência. Ao lançar, escolha “Repetir” para contas fixas como aluguel, escola e salário." : "Nada encerrado."}<//>`
        : html`<div class="list">${series.map((s) => html`<${SeriesRow} key=${s.id} s=${s} />`)}</div>`}
    </div>
    ${reliefs.length || loanReliefs.length ? html`<div class="card"><div class="card-head"><h3>Quando o orçamento alivia</h3></div><div class="list">
      ${reliefs.map((r) => html`<${Item} key=${r.series_id} icon="check" tone="pos" title=${r.label}
        desc=${`última ${r.kind === "parcelado" ? "parcela" : "ocorrência"} em ${f.dmy(r.last)}`}
        end=${html`<span class="money pos">libera ${f.money(r.amount)}/mês</span>`} endSub=${`a partir de ${f.monthShort(r.from_month)}`} />`)}
      ${loanReliefs.length ? html`<${Item} icon="loan" title="Consignados" href="#/consignados"
        desc=${`${f.plural(loanReliefs.length, "contrato termina", "contratos terminam")} no período: veja quando e quanto libera`}
        end=${html`<span class="money pos">libera ${f.money(loanReliefs.reduce((t, r) => t + Number(r.amount), 0))}/mês</span>`} endSub="ao todo" />` : null}
    </div></div>` : null}
    <${LessonHint} id=${view === "recorrente" ? "gastos-invisiveis" : "parcelado-sem-juros"} />
  </div>`;
}

function CommitmentsChart({ data }) {
  const [sel, setSel] = useState(0);
  const m = data.months[sel];
  return html`<div class="card">
    <div class="card-head"><h3>Quanto da renda já está comprometido</h3></div>
    <${Bars} series=${[{ name: "Renda", cls: "a" }, { name: "Comprometido", cls: "b" }]} selected=${sel} onSelect=${setSel}
      rows=${data.months.map((x) => ({ label: f.monthAbbr(x.month), title: f.monthLabel(x.month), values: [x.renda, x.comprometido] }))} />
    ${m ? html`<dl class="kv" style="margin-top:12px">
      <dt>Fixas (recorrentes)</dt><dd>${f.money(m.fixas)}</dd>
      <dt>Parcelas e empréstimos</dt><dd>${f.money(m.parcelas)}</dd>
      <dt>Outros já lançados</dt><dd>${f.money(m.avulsas)}</dd>
      <dt><b>Livre</b></dt><dd><b class=${m.livre < 0 ? "neg" : "pos"}>${f.money(m.livre)}</b>${m.pct !== null ? html` <span class="muted">(${f.pct(m.pct)} comprometido)</span>` : null}</dd>
    </dl>` : null}
  </div>`;
}

function SeriesRow({ s }) {
  const next = s.next_date ? `próxima ${f.dm(s.next_date)}` : s.last_date ? `última ${f.dm(s.last_date)}` : "";
  const left = s.remaining !== null && s.remaining !== undefined ? `faltam ${s.remaining} · ${f.money(s.remaining_amount)}` : f.FREQ[s.frequency];
  return html`<${Item} icon=${s.kind === "parcelado" ? "card" : "repeat"} tone=${s.tx_kind === "receita" ? "pos" : ""} title=${s.description}
    desc=${[accountName(s.account_id), categoryLabel(s.category_id), next].filter(Boolean).join(" · ")}
    end=${html`<span class=${`money ${s.tx_kind === "receita" ? "pos" : ""}`}>${f.money(s.amount)}</span>`} endSub=${left}
    onClick=${() => openSeries(s)} />`;
}

export const openSeries = (s) => openSheet((close) => html`<${SeriesForm} s=${s} close=${close} />`);

function SeriesForm({ s, close }) {
  const [v, setV] = useState({ description: s.description, amount: Number(s.amount), category_id: s.category_id, account_id: s.account_id, notes: s.notes || "" });
  const [end, setEnd] = useState(s.next_date || f.today());
  const put = (p) => setV((x) => ({ ...x, ...p }));
  const save = async () => {
    const diff = {};
    for (const k of Object.keys(v)) if ((v[k] ?? "") !== ((k === "amount" ? Number(s[k]) : s[k]) ?? "")) diff[k] = k === "notes" ? v[k].trim() || null : v[k];
    if (!Object.keys(diff).length) return close(false);
    await api.put(`/api/series/${s.id}`, diff);
    toast("Alteração salva nas próximas ocorrências");
    changed();
    return close(true);
  };
  const stop = async () => {
    if (!(await confirm({ title: "Encerrar", ok: "Encerrar", message: `As ocorrências a partir de ${f.dmy(end)} saem dos lançamentos. As anteriores ficam.` }))) return;
    const r = await api.post(`/api/series/${s.id}/end`, { from_date: end });
    toast(`Encerrado (${f.plural(r.removed, "lançamento removido", "lançamentos removidos")})`);
    changed();
    close(true);
  };
  const remove = async () => {
    if (!(await confirm({ title: `Excluir “${s.description}”?`, danger: true, ok: "Excluir tudo", message: "Todas as ocorrências, inclusive as já pagas, serão excluídas. Para manter o histórico, use Encerrar." }))) return;
    await api.del(`/api/series/${s.id}`);
    toast("Excluído");
    changed();
    close(true);
  };
  return html`<${Sheet} title=${s.kind === "parcelado" ? "Parcelamento" : "Recorrência"} close=${close} foot=${html`
    <button class="btn danger" onClick=${remove}>Excluir</button>
    <a class="btn" href=${`#/lancamentos?period=tudo&series_id=${s.id}`} onClick=${() => close()}>Ver lançamentos</a>
    <${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <div class="form">
      <p class="small muted">${s.kind === "parcelado" ? `${s.count} parcelas · ${s.paid} pagas` : `${f.FREQ[s.frequency]} desde ${f.dmy(s.start_date)}${s.end_date ? ` até ${f.dmy(s.end_date)}` : ""}`}.
        As mudanças valem para as próximas ocorrências ainda não pagas.</p>
      <${Field} label="Descrição"><input value=${v.description} maxlength="255" onInput=${(e) => put({ description: e.target.value })} /><//>
      <div class="two form">
        <${Field} label=${s.kind === "parcelado" ? "Parcela" : "Valor"}><${MoneyInput} value=${v.amount} onInput=${(amount) => put({ amount })} /><//>
        <${Field} label="Conta ou cartão"><${AccountSelect} value=${v.account_id} onChange=${(account_id) => put({ account_id })} /><//>
      </div>
      <${Field} label="Categoria"><${CategorySelect} kind=${s.tx_kind} value=${v.category_id} onChange=${(category_id) => put({ category_id })} /><//>
      <${Field} label="Observação"><textarea maxlength="2000" value=${v.notes} onInput=${(e) => put({ notes: e.target.value })}></textarea><//>
      ${s.active ? html`<div class="card flat stack-sm"><h3>Encerrar</h3>
        <div class="row nowrap"><${Field} label="A partir de"><input type="date" value=${end} onInput=${(e) => setEnd(e.target.value)} /><//>
          <${AsyncButton} cls="btn" style="align-self:flex-end" onClick=${stop}>Encerrar<//></div></div>` : null}
    </div><//>`;
}

// ------------------------------------------------------------ metas
export function Goals() {
  const { data, error } = useData("/api/goals");
  useCelebrate(data);
  const active = (data || []).filter((g) => g.active && !(g.pct >= 1));
  const done = (data || []).filter((g) => !g.active || g.pct >= 1);
  const saved = active.reduce((t, g) => t + Number(g.progress), 0);
  const target = active.reduce((t, g) => t + Number(g.target), 0);
  const monthly = active.reduce((t, g) => t + Number(g.monthly_needed || 0), 0);
  return html`<div class="stack">
    <${Tabs} items=${PLAN_TABS} current="#/planejamento/metas" />
    ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : !data.length
      ? html`<div class="card"><${Empty} icon="flag" title="Nenhuma meta">Reserva de emergência, viagem, troca do carro… Diga quanto e até quando:
          o app monta o plano de quanto guardar por mês.
          <div style="margin-top:12px"><button class="btn primary" onClick=${() => openGoalForm()}><${Icon} name="plus" />Nova meta</button></div><//></div>`
      : html`
        <div class="grid cols-2">
          <div class="card row nowrap" style="gap:16px">
            <${Ring} value=${saved} max=${target} size=${88} stroke=${9} />
            <div class="stack-sm" style="min-width:0"><span class="overline">Guardado nas metas</span>
              <span class="big-num money" style="font-size:28px">${f.money(saved)}</span>
              <span class="small muted">de ${f.money(target)}${monthly ? ` · plano de ${f.money(monthly)}/mês` : ""}</span></div>
          </div>
          <div class="card lime next-step" style="cursor:default">
            <span class="ic"><${Icon} name="flag" /></span>
            <span class="grow"><span class="overline">Nova meta</span><b>Diga quanto e até quando: o plano sai na hora</b></span>
            <button class="go" aria-label="Nova meta" onClick=${() => openGoalForm()}><${Icon} name="plus" /></button>
          </div>
        </div>
        ${active.length ? html`<div class="grid cols-2">${active.map((g) => html`<${GoalCard} key=${g.id} g=${g} />`)}</div>` : null}
        ${done.length ? html`<h2 class="section-title"><span>Concluídas e pausadas</span></h2>
          <div class="grid cols-2">${done.map((g) => html`<${GoalCard} key=${g.id} g=${g} />`)}</div>` : null}`}
    ${data ? html`<${LessonHint} id=${data.some((g) => /reserva/i.test(g.name)) ? "metas-em-passos" : "reserva-de-emergencia"} />` : null}
  </div>`;
}

function GoalCard({ g }) {
  const [hist, setHist] = useState(false);
  const removeContribution = async (c) => {
    if (!(await confirm({ title: "Excluir aporte", ok: "Excluir", danger: true, message: `${f.money(c.amount)} de ${f.dmy(c.date)}.` }))) return;
    await api.del(`/api/goals/${g.id}/contributions/${c.id}`);
    changed();
  };
  const toggle = async () => {
    await api.put(`/api/goals/${g.id}`, { active: !g.active });
    toast(g.active ? "Meta pausada" : "Meta retomada");
    changed();
  };
  const complete = g.pct >= 1;
  return html`<div class=${`card stack ${g.active || complete ? "" : "paused"}`}>
    <div class="row nowrap" style="gap:14px;align-items:flex-start">
      <${Ring} value=${Number(g.progress)} max=${Number(g.target)} size=${72} stroke=${8} />
      <div class="stack-sm grow">
        <div class="row between nowrap"><a class="ellipsis goal-name" href=${`#/planejamento/metas/${g.id}`}>${g.name}</a>
          <button class="icon-btn sm plain" aria-label="Editar meta" onClick=${() => openGoalForm(g)}><${Icon} name="edit" /></button></div>
        <span class="money"><b class="big-num" style="font-size:24px">${f.money(g.progress)}</b> <span class="muted small">de ${f.money(g.target)}</span></span>
        <span class="row" style="gap:6px">${complete ? html`<${Badge} tone="pos">concluída<//>` : !g.active ? html`<${Badge}>pausada<//>`
          : g.late ? html`<${Badge} tone="warn">prazo passou<//>` : g.target_date ? html`<${Badge} tone="accent">até ${f.monthShort(g.target_date)}<//>` : null}</span>
      </div>
    </div>
    ${!complete ? html`<dl class="kv">
      <dt>Falta</dt><dd class="money">${f.money(g.missing)}</dd>
      ${g.monthly_needed ? html`<dt>Seu plano</dt><dd class="money">${f.money(g.monthly_needed)}/mês · ${f.plural(g.months_left, "mês", "meses")}</dd>` : null}
    </dl>` : null}
    <div class="row">
      ${g.account_id ? html`<span class="xs muted grow">Acompanha o saldo de ${g.account}.</span>`
        : html`<button class="btn sm primary" onClick=${() => openContribution(g)}><${Icon} name="plus" />Guardar</button>
          ${g.contributions.length ? html`<button class="btn sm ghost" onClick=${() => setHist(!hist)}>${hist ? "Esconder aportes" : `Aportes (${g.contributions.length})`}</button>` : null}`}
      ${!complete ? html`<button class="btn sm ghost" onClick=${toggle}>${g.active ? "Pausar" : "Retomar"}</button>` : null}
      <a class="btn sm ghost" href=${`#/planejamento/metas/${g.id}`}>Detalhes</a>
    </div>
    ${hist ? html`<div class="list">${g.contributions.map((c) => html`<div class="item" key=${c.id}><span class=${`dot ${Number(c.amount) < 0 ? "" : "pos"}`}><${Icon} name=${Number(c.amount) < 0 ? "out" : "in"} /></span>
      <span class="main"><span class="title money">${f.signed(c.amount)}</span>
      <span class="desc">${f.dmy(c.date)}${c.notes ? ` · ${c.notes}` : ""}</span></span><button class="icon-btn plain" aria-label="Excluir aporte" onClick=${() => removeContribution(c)}><${Icon} name="trash" /></button></div>`)}</div>` : null}
  </div>`;
}

// ------------------------------------------------------------ a tela da meta
const MILESTONES = [[0.25, "Um quarto"], [0.5, "Metade"], [0.75, "Três quartos"], [1, "Meta atingida"]];

export function GoalDetail({ id }) {
  const { data, error } = useData("/api/goals");
  const { data: hist } = useData(`/api/goals/${id}/history`);
  useCelebrate(data);
  if (error && !data) return html`<${ErrorBox} error=${error} />`;
  if (!data) return html`<${Loading} />`;
  const g = data.find((x) => x.id === id);
  if (!g) return html`<${Empty} icon="flag" title="Meta não encontrada"><a class="link" href="#/planejamento/metas">Ver as metas</a><//>`;
  const progress = Number(g.progress);
  const target = Number(g.target);
  const complete = g.pct >= 1;
  const pace = hist ? Number(hist.pace) : null;
  const toggle = async () => {
    await api.put(`/api/goals/${g.id}`, { active: !g.active });
    toast(g.active ? (complete ? "Meta arquivada" : "Meta pausada") : "Meta retomada");
    changed();
  };
  const removeContribution = async (c) => {
    if (!(await confirm({ title: "Excluir aporte", ok: "Excluir", danger: true, message: `${f.money(c.amount)} de ${f.dmy(c.date)}.` }))) return;
    await api.del(`/api/goals/${g.id}/contributions/${c.id}`);
    changed();
  };
  const onTime = hist?.eta && g.target_date ? hist.eta <= f.monthStart(g.target_date) : null;
  return html`<div class="stack goal-detail">
    <div class="grid cols-2">
      <div class=${`card goal-hero ${complete ? "done" : ""}`}>
        <${Ring} value=${progress} max=${target} size=${132} stroke=${12} label=${g.pct !== null ? f.pct(Math.min(g.pct, 1)) : "—"} />
        <div class="stack-sm grow" style="min-width:0">
          <span class="overline">${complete ? "Meta atingida" : !g.active ? "Meta pausada" : g.target_date ? `Até ${f.monthLabel(g.target_date)}` : "Sem prazo"}</span>
          <h2 class="goal-title">${g.name}</h2>
          <span><b class="big-num money" style="font-size:30px">${f.money(progress)}</b> <span class="small">de ${f.money(target)}</span></span>
          ${complete ? null : html`<span class="small">Faltam <b class="money">${f.money(g.missing)}</b>${g.monthly_needed ? html` · plano de <b class="money">${f.money(g.monthly_needed)}</b>/mês` : null}</span>`}
        </div>
      </div>
      <div class="card stack">
        <div class="card-head"><h3>Marcos</h3><span class="small muted">${MILESTONES.filter(([p]) => g.pct >= p).length} de 4</span></div>
        <div class="milestones">${MILESTONES.map(([p, label]) => html`<div class=${`milestone ${g.pct >= p ? "on" : ""}`} key=${p}>
          <span class="tick">${g.pct >= p ? html`<${Icon} name=${p === 1 ? "trophy" : "check"} />` : `${p * 100}%`}</span>
          <span class="stack-sm"><b>${label}</b><span class="xs muted money">${f.money(target * p)}</span></span></div>`)}</div>
        <div class="row">
          ${g.account_id ? html`<a class="btn sm" href=${`#/contas/conta/${g.account_id}`}><${Icon} name="bank" />Conta ${g.account}</a>`
            : html`<button class="btn sm primary" onClick=${() => openContribution(g)}><${Icon} name="plus" />Guardar</button>
              <button class="btn sm" onClick=${() => openContribution(g, true)}><${Icon} name="out" />Retirar</button>`}
          <button class="btn sm ghost" onClick=${() => openGoalForm(g)}><${Icon} name="edit" />Editar</button>
          <button class="btn sm ghost" onClick=${toggle}>${g.active ? (complete ? "Arquivar" : "Pausar") : "Retomar"}</button>
        </div>
      </div>
    </div>

    ${!complete && hist ? html`<div class="card stack-sm">
      <div class="card-head"><h3>No seu ritmo</h3></div>
      ${pace > 0 ? html`<p>Nos últimos 3 meses o guardado cresceu <b class="money">${f.money(pace)}</b> por mês.
          ${hist.eta ? html` Nesse ritmo, a meta chega em <b>${f.monthLabel(hist.eta)}</b>${onTime === true ? " — dentro do prazo." : onTime === false ? " — depois do prazo." : "."}` : null}</p>
          ${onTime === false && g.monthly_needed ? html`<p class="small warn">Para chegar em ${f.monthLabel(g.target_date)}, o plano pede ${f.money(g.monthly_needed)} por mês: ${f.money(Number(g.monthly_needed) - pace)} a mais que o ritmo atual. Um prazo maior também resolve.</p>` : null}`
        : html`<p class="muted">Nos últimos 3 meses o guardado não cresceu. ${g.account_id ? `Transferir para ${g.account} faz a meta andar.` : "Registre um aporte para a meta andar."}</p>`}
    </div>` : null}

    ${hist?.points?.length >= 2 ? html`<div class="card">
      <div class="card-head"><h3>Evolução</h3><span class="small muted">guardado no fim de cada mês</span></div>
      <${Line} points=${hist.points.map((p) => ({ label: f.monthAbbr(p.month), title: f.monthLabel(p.month), value: Number(p.value) }))} />
    </div>` : null}

    ${!g.account_id ? html`<div class="card">
      <div class="card-head"><h3>Aportes</h3><span class="small muted">${f.plural(g.contributions.length, "registro", "registros")}</span></div>
      ${g.contributions.length ? html`<div class="list">${g.contributions.map((c) => html`<div class="item" key=${c.id}>
        <span class=${`dot ${Number(c.amount) < 0 ? "" : "pos"}`}><${Icon} name=${Number(c.amount) < 0 ? "out" : "in"} /></span>
        <span class="main"><span class="title money">${f.signed(c.amount)}</span><span class="desc">${f.dmy(c.date)}${c.notes ? ` · ${c.notes}` : ""}</span></span>
        <button class="icon-btn plain" aria-label="Excluir aporte" onClick=${() => removeContribution(c)}><${Icon} name="trash" /></button></div>`)}</div>`
        : html`<p class="small muted">Nenhum aporte ainda. Toque em Guardar quando separar dinheiro para esta meta.</p>`}
    </div>` : null}
    <${LessonHint} id=${complete ? "metas-em-passos" : "pague-se-primeiro"} />
  </div>`;
}

// ------------------------------------------------------------ meta atingida
const CELEBRATED = "financi-metas-comemoradas";
const readCelebrated = () => { try { return JSON.parse(localStorage.getItem(CELEBRATED)) || []; } catch { return []; } };
let celebrating = false;

/** Comemora (uma vez por meta, neste aparelho) quando uma meta ativa chega a 100%. */
function useCelebrate(goals) {
  useEffect(() => {
    if (!goals || celebrating) return;
    const done = readCelebrated();
    const g = goals.find((x) => x.active && x.pct >= 1 && !done.includes(x.id));
    if (!g) return;
    try { localStorage.setItem(CELEBRATED, JSON.stringify([...done, g.id].slice(-100))); } catch { /* navegação privada */ }
    celebrating = true;
    openSheet((close) => html`<${Celebration} g=${g} close=${close} />`).finally(() => { celebrating = false; });
  }, [goals]);
}

const CONFETTI = Array.from({ length: 28 }, (_, i) => ({
  left: (i * 37) % 100, delay: ((i * 53) % 90) / 100, dur: 1.8 + ((i * 29) % 12) / 10, color: ["lime", "purple", "orange", "navy"][i % 4], rot: (i * 47) % 360,
}));

function Celebration({ g, close }) {
  const next = () => { close(); openGoalForm(); };
  return html`<${Sheet} title="" close=${close}>
    <div class="celebration">
      <div class="confetti" aria-hidden="true">${CONFETTI.map((c, i) => html`<i key=${i} class=${c.color}
        style=${`left:${c.left}%;animation-delay:${c.delay}s;animation-duration:${c.dur}s;transform:rotate(${c.rot}deg)`}></i>`)}</div>
      <span class="trophy"><${Icon} name="trophy" /></span>
      <h2>Meta atingida!</h2>
      <p>Você juntou <b class="money">${f.money(g.progress)}</b> para <b>${g.name}</b>.</p>
      <p class="small muted">Cada aporte contou. Se quiser, arquive esta meta e comece a próxima — o hábito de guardar já está criado.</p>
      <div class="row" style="justify-content:center">
        <button class="btn primary" onClick=${next}><${Icon} name="flag" />Criar a próxima meta</button>
        <a class="btn" href=${`#/planejamento/metas/${g.id}`} onClick=${() => close()}>Ver a meta</a>
      </div>
    </div>
  <//>`;
}

const openContribution = (g, out = false) => openSheet((close) => html`<${ContributionForm} g=${g} out=${out} close=${close} />`);

function ContributionForm({ g, out = false, close }) {
  const [v, setV] = useState({ amount: null, date: f.today(), notes: "", out });
  const save = async () => {
    if (!v.amount) return toast("Informe o valor");
    await api.post(`/api/goals/${g.id}/contributions`, { amount: v.out ? -v.amount : v.amount, date: v.date, notes: v.notes.trim() || null });
    toast(v.out ? "Retirada registrada" : "Aporte registrado");
    changed();
    close(true);
  };
  return html`<${Sheet} title=${g.name} close=${close} foot=${html`<${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <div class="form">
      <${Seg} full value=${v.out ? "out" : "in"} onChange=${(x) => setV({ ...v, out: x === "out" })} options=${[["in", "Guardar"], ["out", "Retirar"]]} />
      <${Field} label="Valor"><${MoneyInput} big autofocus value=${v.amount} onInput=${(amount) => setV({ ...v, amount })} /><//>
      <${Field} label="Data"><input type="date" value=${v.date} onInput=${(e) => setV({ ...v, date: e.target.value })} /><//>
      <${Field} label="Observação"><input value=${v.notes} maxlength="255" onInput=${(e) => setV({ ...v, notes: e.target.value })} /><//>
    </div><//>`;
}

export const openGoalForm = (g = null, preset = {}) => openSheet((close) => html`<${GoalForm} g=${g} preset=${preset} close=${close} />`);

/** Meses inteiros até a data (a mesma conta do servidor: dias ÷ 30,44, no mínimo 1). */
const monthsUntil = (iso) => Math.max(1, Math.round((f.parse(iso) - f.parse(f.today())) / 86400000 / 30.44));
const PLAN_MONTHS = [6, 12, 24];

function GoalForm({ g, preset = {}, close }) {
  const { accounts } = useStore();
  const [v, setV] = useState({ name: g?.name || preset.name || "", target: g ? Number(g.target) : null, target_date: g?.target_date || "", account_id: g?.account_id ?? null,
    notes: g?.notes || "", active: g ? g.active : true, linked: !!g?.account_id });
  const { data: cap } = useData("/api/goals/capacity");
  const put = (p) => setV((s) => ({ ...s, ...p }));
  const save = async () => {
    if (!v.name.trim()) return toast("Dê um nome à meta");
    if (!v.target) return toast("Informe o valor da meta");
    const body = { name: v.name.trim(), target: v.target, target_date: v.target_date || null, account_id: v.linked ? v.account_id : null,
      notes: v.notes.trim() || null, active: v.active };
    if (v.linked && !v.account_id) return toast("Escolha a conta");
    if (g) await api.put(`/api/goals/${g.id}`, body);
    else await api.post("/api/goals", body);
    toast("Meta salva");
    changed();
    close(true);
  };
  const remove = async () => {
    if (!(await confirm({ title: `Excluir a meta “${g.name}”?`, danger: true, ok: "Excluir", message: "Os aportes registrados nela também saem." }))) return;
    await api.del(`/api/goals/${g.id}`);
    toast("Meta excluída");
    changed();
    close(true);
  };

  // o plano: quanto guardar por mês para chegar no prazo, comparado com o que sobra em média
  const saved = v.linked ? Number(accounts.find((a) => a.id === v.account_id)?.balance || 0)
    : g && !g.account_id ? g.contributions.reduce((t, c) => t + Number(c.amount), 0) : 0;
  const missing = Math.max(0, (v.target || 0) - saved);
  const months = v.target_date && v.target_date > f.today() ? monthsUntil(v.target_date) : null;
  const monthly = months && missing ? missing / months : null;
  const room = cap?.media_sobra !== null && cap?.media_sobra !== undefined ? Number(cap.media_sobra) : null;
  const dateIn = (n) => { const d = f.parse(f.today()); return f.iso(new Date(d.getFullYear(), d.getMonth() + n, d.getDate())); };
  const options = PLAN_MONTHS.map((n) => ({ n, date: dateIn(n), amount: missing / n }));
  if (room && room > 0 && missing) {
    const n = Math.ceil(missing / room);
    if (n <= 120 && !PLAN_MONTHS.includes(n)) options.push({ n, date: dateIn(n), amount: missing / n, fit: true });
  }

  return html`<${Sheet} title=${g ? "Editar meta" : "Nova meta"} close=${close} foot=${html`
    ${g ? html`<button class="btn danger" onClick=${remove}>Excluir</button>` : null}<${AsyncButton} cls="btn primary" onClick=${save}>${months ? "Usar este plano" : "Salvar"}<//>`}>
    <div class="form">
      <${Field} label="Nome"><input value=${v.name} maxlength="255" placeholder="Ex.: Reserva de emergência" onInput=${(e) => put({ name: e.target.value })} /><//>
      <${Field} label="Quanto você quer juntar"><${MoneyInput} big value=${v.target} onInput=${(target) => put({ target })} /><//>
      <${Switch} checked=${v.linked} onChange=${(linked) => put({ linked })} label="Acompanhar o saldo de uma conta" hint="Ex.: a poupança onde você guarda; sem conta, registre os aportes à mão" />
      ${v.linked ? html`<${Field} label="Conta"><${AccountSelect} which="noncard" value=${v.account_id} empty="Escolha" onChange=${(account_id) => put({ account_id })} /><//>` : null}

      ${v.target ? html`<div class="stack-sm">
        <h3>Seu plano</h3>
        ${missing ? html`<div class="plan-options" role="radiogroup" aria-label="Prazo">${options.map((o) => html`<button type="button" role="radio"
          aria-checked=${v.target_date === o.date} class=${`chip ${v.target_date === o.date ? "on" : ""}`} onClick=${() => put({ target_date: o.date })}>
          <b class="money">${f.money(o.amount)}</b><small>${o.fit ? `no seu ritmo · ${o.n} meses` : `por mês · ${o.n} meses`}</small></button>`)}</div>` : null}
        <${Field} label="Ou escolha a data"><input type="date" value=${v.target_date} min=${f.today()} onInput=${(e) => put({ target_date: e.target.value })} /><//>
        <div class="plan-head">
          ${monthly ? html`<span class="small">Guardar por mês</span><span class="val money">${f.money(monthly)}</span>`
            : missing ? html`<span class="small">Escolha um prazo para ver quanto guardar por mês.</span>` : html`<span class="small"><b>Meta já atingida</b> com o que está guardado.</span>`}
          <dl class="kv" style="margin-top:8px">
            <dt>Meta</dt><dd class="money">${f.money(v.target)}</dd>
            <dt>Já guardado</dt><dd class="money">${f.money(saved)}</dd>
            <dt>Falta</dt><dd class="money">${f.money(missing)}</dd>
            ${months ? html`<dt>Meses até o prazo</dt><dd>${months}</dd>` : null}
          </dl>
        </div>
        ${room !== null ? html`<p class=${`small ${monthly && room < monthly ? "warn" : "muted"}`}>
          ${room <= 0 ? `Nos últimos ${f.plural(cap.meses, "mês", "meses")} as despesas passaram das receitas: para guardar, algum gasto precisa cair.`
            : monthly && monthly > room ? `Esse plano pede mais do que sobrou em média nos últimos ${f.plural(cap.meses, "mês", "meses")} (${f.money(room)}). Um prazo maior deixa mais folga.`
            : `Sobrou em média ${f.money(room)} por mês nos últimos ${f.plural(cap.meses, "mês", "meses")}${monthly ? `: o plano usa ${f.pct(monthly / room)} disso.` : "."}`}</p>` : null}
      </div>` : null}

      ${g ? html`<${Switch} checked=${v.active} onChange=${(active) => put({ active })} label="Meta ativa" hint="Pausada, ela sai do Início e da soma das metas" />` : null}
      <${Field} label="Observação"><textarea maxlength="2000" value=${v.notes} onInput=${(e) => put({ notes: e.target.value })}></textarea><//>
    </div><//>`;
}
