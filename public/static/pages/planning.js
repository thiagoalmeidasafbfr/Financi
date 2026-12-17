// Planejamento: orçamento por categoria, compromissos (recorrentes e parcelamentos) e metas.
import { html, useState } from "../vendor/preact-htm.js";
import { api, qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { go } from "../lib/router.js";
import { accountName, changed, openSheet, toast, useData, useStore, withPerson } from "../lib/store.js";
import { Bars } from "../ui/charts.js";
import {
  AccountSelect, AsyncButton, Badge, CategorySelect, Empty, ErrorBox, Field, Icon, Item, Kpi, Loading, MoneyInput, MonthNav, Progress, Seg, Sheet,
  Switch, Tabs, categoryLabel, confirm,
} from "../ui/components.js";

export const PLAN_TABS = [["#/planejamento/orcamento", "Orçamento"], ["#/planejamento/compromissos", "Recorrentes e parcelas"], ["#/planejamento/metas", "Metas"]];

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
  return html`<div class="stack">
    <${Tabs} items=${PLAN_TABS} current="#/planejamento/orcamento" />
    ${nav}
    <div class="card"><div class="kpis">
      <${Kpi} big label=${left < 0 ? "Acima do orçamento" : "Livre no orçamento"} value=${Math.abs(left)} tone=${left < 0 ? "neg" : ""}
        sub=${`gasto ${f.money(t.spent_budgeted)} de ${f.money(t.limit)} nas categorias com limite`} />
      <${Kpi} label="Receitas do mês" value=${data.income} sub=${t.limit ? `limites somam ${f.pct(data.income ? t.limit / data.income : null)} da receita` : null} />
      <${Kpi} label="Sem limite" value=${t.unbudgeted} sub=${t.uncategorized ? `${f.money(t.uncategorized)} sem categoria` : "gasto em categorias sem limite"} />
    </div>
    ${t.limit ? html`<div style="margin-top:16px"><${Progress} value=${t.spent_budgeted} max=${t.limit} mark=${pace} />
      <p class="xs muted" style="margin-top:6px">${pace !== null && pace < 1 && pace > 0 ? `A marca mostra o dia ${data.elapsed} de ${data.days}: gastar abaixo dela mantém o ritmo.` : ""}</p></div>` : null}
    </div>
    ${!budgeted.length ? html`<div class="card"><${Empty} icon="target" title="Nenhum limite definido">Toque numa categoria abaixo para definir quanto pode gastar por mês,
      ou use “Sugerir pela média” para partir do que você gastou nos últimos 3 meses.<//></div>` : html`<div class="card"><div class="list">
      ${budgeted.map((r) => html`<${BudgetRow} key=${r.category_id} r=${r} month=${month} pace=${pace} open=${open === r.category_id} toggle=${() => setOpen(open === r.category_id ? null : r.category_id)} />`)}</div></div>`}
    ${free.length ? html`<div class="card"><div class="card-head"><h3>Sem limite</h3><span class="small muted">toque para definir</span></div><div class="list">
      ${freeShown.map((r) => html`<${Item} key=${r.category_id} title=${r.name} desc=${Number(r.previous) ? `mês passado ${f.money(r.previous)}` : null}
        end=${html`<span class="money">${f.money(r.spent)}</span>`} onClick=${() => openLimit(r, month)} />`)}</div>
      ${free.length > active.length ? html`<button class="link small" style="margin-top:10px" onClick=${() => setAllFree(!allFree)}>
        ${allFree ? "Mostrar só as que tiveram gasto" : `Mostrar mais ${f.plural(free.length - active.length, "categoria sem gasto", "categorias sem gasto")}`}</button>` : null}</div>` : null}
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
    ${data?.reliefs?.length ? html`<div class="card"><div class="card-head"><h3>Quando o orçamento alivia</h3></div><div class="list">
      ${data.reliefs.map((r) => html`<${Item} key=${r.series_id} icon="check" tone="pos" title=${r.label}
        desc=${`última ${r.kind === "parcelado" || r.kind === "emprestimo" ? "parcela" : "ocorrência"} em ${f.dmy(r.last)}`}
        end=${html`<span class="money pos">libera ${f.money(r.amount)}/mês</span>`} endSub=${`a partir de ${f.monthShort(r.from_month)}`} />`)}</div></div>` : null}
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

const openSeries = (s) => openSheet((close) => html`<${SeriesForm} s=${s} close=${close} />`);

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
  return html`<div class="stack">
    <${Tabs} items=${PLAN_TABS} current="#/planejamento/metas" />
    <div class="row between"><span class="muted small">Guarde para um objetivo: o app mostra quanto falta e quanto guardar por mês.</span>
      <button class="btn primary" onClick=${() => openGoalForm()}><${Icon} name="plus" />Nova meta</button></div>
    ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : !data.length
      ? html`<div class="card"><${Empty} icon="flag" title="Nenhuma meta">Reserva de emergência, viagem, troca do carro…<//></div>`
      : html`<div class="grid cols-2">${data.map((g) => html`<${GoalCard} key=${g.id} g=${g} />`)}</div>`}
  </div>`;
}

function GoalCard({ g }) {
  const [hist, setHist] = useState(false);
  const removeContribution = async (c) => {
    if (!(await confirm({ title: "Excluir aporte", ok: "Excluir", danger: true, message: `${f.money(c.amount)} de ${f.dmy(c.date)}.` }))) return;
    await api.del(`/api/goals/${g.id}/contributions/${c.id}`);
    changed();
  };
  return html`<div class=${`card stack-sm ${g.active ? "" : "faint"}`}>
    <div class="row between nowrap"><b class="ellipsis">${g.name}</b>
      <span class="row nowrap">${g.pct >= 1 ? html`<${Badge} tone="pos">concluída<//>` : g.late ? html`<${Badge} tone="neg">prazo passou<//>` : null}
        <button class="icon-btn" aria-label="Editar meta" onClick=${() => openGoalForm(g)}><${Icon} name="edit" /></button></span></div>
    <div class="row between"><span class="money" style="font-size:22px;font-weight:650">${f.money(g.progress)}</span><span class="muted small">de ${f.money(g.target)}</span></div>
    <${Progress} value=${Number(g.progress)} max=${Number(g.target)} tone="pos" />
    <div class="small muted">${g.missing > 0 ? `Faltam ${f.money(g.missing)}` : "Meta atingida"}${g.target_date ? ` · até ${f.dmy(g.target_date)}` : ""}
      ${g.monthly_needed && g.missing > 0 ? html`<br />Guardar <b class="money">${f.money(g.monthly_needed)}</b> por mês (${f.plural(g.months_left, "mês", "meses")}).` : null}</div>
    ${g.account_id ? html`<span class="xs muted">Acompanha o saldo de ${g.account}.</span>` : html`<div class="row">
      <button class="btn sm primary" onClick=${() => openContribution(g)}>Guardar</button>
      ${g.contributions.length ? html`<button class="link" onClick=${() => setHist(!hist)}>${hist ? "Esconder" : `Aportes (${g.contributions.length})`}</button>` : null}</div>`}
    ${hist ? html`<div class="list">${g.contributions.map((c) => html`<div class="item" key=${c.id}><span class="main"><span class="title money">${f.signed(c.amount)}</span>
      <span class="desc">${f.dmy(c.date)}${c.notes ? ` · ${c.notes}` : ""}</span></span><button class="icon-btn" aria-label="Excluir aporte" onClick=${() => removeContribution(c)}><${Icon} name="trash" /></button></div>`)}</div>` : null}
  </div>`;
}

const openContribution = (g) => openSheet((close) => html`<${ContributionForm} g=${g} close=${close} />`);

function ContributionForm({ g, close }) {
  const [v, setV] = useState({ amount: null, date: f.today(), notes: "", out: false });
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

const openGoalForm = (g = null) => openSheet((close) => html`<${GoalForm} g=${g} close=${close} />`);

function GoalForm({ g, close }) {
  const [v, setV] = useState({ name: g?.name || "", target: g ? Number(g.target) : null, target_date: g?.target_date || "", account_id: g?.account_id ?? null,
    notes: g?.notes || "", active: g ? g.active : true, linked: !!g?.account_id });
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
  return html`<${Sheet} title=${g ? "Editar meta" : "Nova meta"} close=${close} foot=${html`
    ${g ? html`<button class="btn danger" onClick=${remove}>Excluir</button>` : null}<${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <div class="form">
      <${Field} label="Nome"><input value=${v.name} maxlength="255" placeholder="Ex.: Reserva de emergência" onInput=${(e) => put({ name: e.target.value })} /><//>
      <div class="two form">
        <${Field} label="Valor da meta"><${MoneyInput} value=${v.target} onInput=${(target) => put({ target })} /><//>
        <${Field} label="Prazo (opcional)"><input type="date" value=${v.target_date} onInput=${(e) => put({ target_date: e.target.value })} /><//>
      </div>
      <${Switch} checked=${v.linked} onChange=${(linked) => put({ linked })} label="Acompanhar o saldo de uma conta" hint="Ex.: a poupança onde você guarda; sem conta, registre os aportes à mão" />
      ${v.linked ? html`<${Field} label="Conta"><${AccountSelect} which="noncard" value=${v.account_id} empty="Escolha" onChange=${(account_id) => put({ account_id })} /><//>` : null}
      ${g ? html`<${Switch} checked=${v.active} onChange=${(active) => put({ active })} label="Meta ativa" />` : null}
      <${Field} label="Observação"><textarea maxlength="2000" value=${v.notes} onInput=${(e) => put({ notes: e.target.value })}></textarea><//>
    </div><//>`;
}
