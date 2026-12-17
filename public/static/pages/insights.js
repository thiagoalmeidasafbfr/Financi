// Visão geral (Relatórios): semana, mês ou ano em frases simples e números — o que mudou, para onde foi o dinheiro,
// receitas × despesas, gasto por dia, contas fixas e maiores gastos. Os insights vêm do servidor (sem IA).
import { html } from "../vendor/preact-htm.js";
import { qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { useData, useStore, withPerson } from "../lib/store.js";
import { Bars, Donut, MiniBars } from "../ui/charts.js";
import { Delta, Empty, ErrorBox, Icon, Loading, Progress, Seg } from "../ui/components.js";
import { lessonById } from "../lib/lessons.js";
import { openAssistant } from "./assistant.js";
import { editTransaction, openEntry } from "./entry.js";

const PERIODS = [["semana", "Semana"], ["mes", "Mês"], ["ano", "Ano"]];
const WEEKDAY = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
// a lição que explica cada tipo de insight ("por que isso importa")
const LESSON = { subiu: "montar-orcamento", maior: "para-onde-vai", poupanca: "pague-se-primeiro", fim_de_semana: "compras-por-impulso",
  recorrentes: "gastos-invisiveis" };
const ICON = { subiu: "in", caiu: "out", maior: "chart", poupanca: "piggy", fim_de_semana: "calendar", recorrentes: "repeat", maior_gasto: "tag", vazio: "sparkle" };

/** Para onde leva cada insight (uma ação por vez). */
function action(i, data) {
  const range = `period=custom&start=${data.start}&end=${data.end}`;
  if (i.category_id !== undefined && i.category_id !== null) return { href: `#/lancamentos?${range}&category_id=${i.category_id}`, label: "Ver lançamentos" };
  if (i.kind === "poupanca") return { href: "#/planejamento/metas", label: i.tone === "warn" ? "Ver orçamento" : "Guardar numa meta" };
  if (i.kind === "recorrentes") return { href: "#/planejamento/compromissos", label: "Revisar recorrentes" };
  if (i.kind === "fim_de_semana") return { href: "#/planejamento/orcamento", label: "Definir um limite" };
  if (i.kind === "maior_gasto" && data.largest[0]) return { onClick: () => editTransaction(data.largest[0].id), label: "Abrir lançamento" };
  if (i.kind === "vazio") return { onClick: () => openEntry(), label: "Lançar agora" };
  return null;
}

export function InsightCard({ i, data, compact }) {
  const a = action(i, data);
  const lesson = i.tone === "warn" && i.kind === "poupanca" ? lessonById("montar-orcamento") : lessonById(LESSON[i.kind]);
  return html`<article class=${`insight ${i.tone || ""} ${compact ? "compact" : ""}`}>
    <span class="ic"><${Icon} name=${ICON[i.kind] || "sparkle"} /></span>
    <div class="body"><h4>${i.title}</h4><p>${i.text}</p>
      <div class="links">${a ? (a.href ? html`<a class="link" href=${a.href}>${a.label}</a>` : html`<button class="link" onClick=${a.onClick}>${a.label}</button>`) : null}
        ${lesson && !compact ? html`<a class="why" href=${`#/aprender/${lesson.id}`}><${Icon} name="book" />Por que isso importa</a>` : null}</div></div>
  </article>`;
}

const shiftRef = (period, start, n) => (period === "semana" ? f.addDays(start, 7 * n)
  : period === "ano" ? `${Number(start.slice(0, 4)) + n}-01-01` : f.addMonths(start, n));
const trendLabel = (period, s) => (period === "semana" ? f.dm(s) : period === "ano" ? s.slice(0, 4) : f.monthAbbr(s));
const trendTitle = (period, s, e) => (period === "semana" ? `${f.dm(s)} a ${f.dm(e)}` : period === "ano" ? s.slice(0, 4) : f.monthLabel(s));

/** Linha de comparação do bloco: no período em andamento, até hoje contra o mesmo ponto do anterior. */
const VsPrevious = ({ data, field, prev }) => html`<span class="tile-sub">${data.previous.partial
  ? `${f.money(data.to_date[field])} até hoje · ${prev}: ${f.money(data.previous[field])}` : `${prev}: ${f.money(data.previous[field])}`}</span>`;

export function Overview({ q, set }) {
  const { person, status } = useStore();
  const period = PERIODS.some(([p]) => p === q.per) ? q.per : "mes";
  const ref = q.ref || f.today();
  const { data, error } = useData(withPerson(`/api/reports/insights${qs({ period, date: ref })}`, person));
  if (error && !data) return html`<${ErrorBox} error=${error} />`;
  if (!data) return html`<${Loading} />`;
  const prevShort = period === "semana" ? "semana anterior" : period === "ano" ? data.previous.start.slice(0, 4) : f.monthName(data.previous.start);
  const prevLabel = data.previous.partial ? `${data.previous.label} até ${f.dm(data.previous.end)}` : data.previous.label;
  // períodos antes do primeiro lançamento não entram nas barras
  const first = data.trend.findIndex((r) => Number(r.receitas) || Number(r.despesas));
  const trend = first > 0 ? data.trend.slice(first) : data.trend;
  const cats = data.categories;
  const range = `period=custom&start=${data.start}&end=${data.end}`;
  return html`<div class="stack">
    <div class="toolbar">
      <${Seg} value=${period} options=${PERIODS} onChange=${(p) => set({ per: p, ref: null })} />
      <div class="month-nav">
        <button class="icon-btn" aria-label="Período anterior" onClick=${() => set({ ref: shiftRef(period, data.start, -1) })}><${Icon} name="left" /></button>
        <span class="label" style="cursor:default">${data.label}</span>
        <button class="icon-btn" aria-label="Próximo período" onClick=${() => set({ ref: shiftRef(period, data.start, 1) })}><${Icon} name="right" /></button>
      </div>
      ${data.current ? null : html`<button class="btn ghost sm" onClick=${() => set({ ref: null })}>Voltar para hoje</button>`}
    </div>

    <section class="stack-sm" aria-label="Insights">
      <div class="section-head"><h3>O que mudou</h3><span class="small muted grow">comparado com ${prevLabel}</span>
        ${status?.ai ? html`<button class="btn sm ghost" onClick=${() => openAssistant(`Me explique o que mudou no meu dinheiro em ${data.label} e o que eu posso fazer.`)}><${Icon} name="chat" />Perguntar</button>` : null}</div>
      <div class="insights">${data.insights.map((i) => html`<${InsightCard} key=${i.kind} i=${i} data=${data} />`)}</div>
    </section>

    <div class="tiles four">
      <div class="tile lime"><div class="top">Receitas<span class="ic"><${Icon} name="in" /></span></div>
        <span class="val money">${f.money(data.receitas)}</span>
        <${VsPrevious} data=${data} field="receitas" prev=${prevShort} />
        <${MiniBars} values=${trend.map((r) => r.receitas)} /></div>
      <div class="tile purple"><div class="top">Despesas<span class="ic"><${Icon} name="out" /></span></div>
        <span class="val money">${f.money(data.despesas)}</span>
        <${VsPrevious} data=${data} field="despesas" prev=${prevShort} />
        <${MiniBars} values=${trend.map((r) => r.despesas)} /></div>
      <div class="tile plain"><div class="top">Taxa de poupança<span class="ic"><${Icon} name="piggy" /></span></div>
        <span class=${`val ${data.poupanca !== null && data.poupanca < 0 ? "neg" : ""}`}>${data.poupanca === null ? "—" : f.pct(data.poupanca)}</span>
        <span class="xs muted">${data.receitas > 0 ? `${data.resultado < 0 ? "faltaram" : "sobraram"} ${f.money(Math.abs(data.resultado))}` : "sem receitas no período"}</span></div>
      <div class="tile plain"><div class="top">Média por dia<span class="ic"><${Icon} name="calendar" /></span></div>
        <span class="val money">${data.media_dia === null ? "—" : f.money(data.media_dia)}</span>
        <span class="xs muted">${data.dias ? `em ${f.plural(data.dias, "dia", "dias")}${data.current ? " até hoje" : ""}` : "período ainda não começou"}</span></div>
    </div>

    <div class="grid cols-2">
      <div class="card">
        <div class="card-head"><h3>Para onde foi</h3><a class="see-all" href=${`#/relatorios?view=categorias&per=${period === "ano" ? "ano" : period === "mes" ? "mes" : "custom"}&month=${data.start.slice(0, 7)}&ano=${data.start.slice(0, 4)}&start=${data.start}&end=${data.end}`}>Detalhar<${Icon} name="right" /></a></div>
        ${!cats.length ? html`<${Empty} icon="chart">Nenhum gasto neste período.<//>` : html`
          <${Donut} parts=${cats.map((c) => ({ label: c.name, value: Number(c.total) }))} center=${f.money(data.despesas).replace(/,\d\d$/, "")} sub="gasto" />
          <div class="stack-sm" style="margin-top:12px">${cats.slice(0, 6).map((c) => html`<a class="catbar" key=${c.category_id ?? "none"}
            href=${`#/lancamentos?${range}&category_id=${c.category_id ?? 0}`}>
            <span class="ellipsis">${c.name} <span class="muted xs">${f.pct(c.pct)}</span></span>
            <span class="row nowrap"><${Delta} now=${c.to_date} before=${c.previous} inverse=${true} /><b class="money">${f.money(c.total)}</b></span>
            <${Progress} value=${c.total} max=${cats[0].total} tone="goal" /></a>`)}</div>`}
      </div>
      <div class="card">
        <div class="card-head"><h3>Receitas × despesas</h3><span class="row small muted" style="gap:12px">
          <span><i class="legend-dot a"></i>Receitas</span><span><i class="legend-dot b"></i>Despesas</span></span></div>
        <${Bars} key=${data.start} series=${[{ name: "Receitas", cls: "a" }, { name: "Despesas", cls: "b" }]}
          rows=${trend.map((r) => ({ label: trendLabel(period, r.start), title: trendTitle(period, r.start, r.end), values: [r.receitas, r.despesas],
            extra: period === "semana" ? null : html`<span>Sobrou: <b class=${`money ${r.receitas - r.despesas < 0 ? "neg" : "pos"}`}>${f.money(r.receitas - r.despesas)}</b></span>` }))} />
      </div>
    </div>

    ${data.daily.length ? html`<div class="card">
      <div class="card-head"><h3>Gasto por dia</h3>${data.media_dia !== null ? html`<span class="small muted">média de <b class="money">${f.money(data.media_dia)}</b> por dia</span>` : null}</div>
      <${Bars} height=${150} series=${[{ name: "Gasto", cls: "b" }]} key=${data.start}
        initial=${data.current ? data.daily.findIndex((d) => d.date === data.today) : undefined}
        rows=${data.daily.map((d) => ({ label: period === "semana" ? WEEKDAY[f.parse(d.date).getDay()] : String(Number(d.date.slice(8, 10))), title: f.longDate(d.date), values: [d.despesas] }))} />
    </div>` : null}

    <div class="grid cols-2">
      <div class="card">
        <div class="card-head"><div><h3>Contas fixas</h3><span class="small muted">recorrências ativas, em valor por mês</span></div>
          <b class="money">${f.money(data.recurring_month)}</b></div>
        ${!data.recurring.length ? html`<${Empty} icon="repeat">Nenhuma despesa recorrente. Ao lançar, marque “Repetir” para aluguel, assinaturas e contas.<//>`
          : html`<div class="list">${data.recurring.slice(0, 8).map((r) => html`<a class="item" key=${r.series_id} href="#/planejamento/compromissos">
            <span class="main"><span class="title">${r.description}</span><span class="desc">${r.category} · próxima em ${f.dm(r.next_date)}</span></span>
            <span class="end"><span class="money">${f.money(r.per_month)}</span>${r.frequency !== "mensal" ? html`<span class="xs muted">${f.money(r.amount)} ${f.FREQ[r.frequency]}</span>` : null}</span></a>`)}
            ${data.recurring.length > 8 ? html`<a class="link" href="#/planejamento/compromissos">Ver todas (${data.recurring.length})</a>` : null}</div>`}
      </div>
      <div class="card">
        <div class="card-head"><h3>Maiores gastos</h3></div>
        ${!data.largest.length ? html`<${Empty} icon="tag">Nenhum gasto neste período.<//>`
          : html`<div class="list">${data.largest.map((t) => html`<button class="item" key=${t.id} onClick=${() => editTransaction(t.id)}>
            <span class="main"><span class="title">${t.description}</span><span class="desc">${t.category} · ${f.dm(t.date)}</span></span>
            <span class="end"><span class="money">${f.money(t.amount)}</span></span></button>`)}</div>`}
      </div>
    </div>
    <p class="xs muted">Pela data de competência (compra no cartão conta na data da compra), pagos e pendentes. Transferências e pagamentos de fatura não entram.
      ${data.previous.partial ? " Com o período em andamento, a comparação usa o anterior até o mesmo ponto." : ""}</p>
  </div>`;
}
