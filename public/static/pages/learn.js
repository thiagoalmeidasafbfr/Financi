// Aprender: lições curtas sobre orçamento, reserva, metas, cartão e dívidas — cada uma com o que levar e uma ação no
// próprio app. As lidas ficam guardadas no aparelho. LessonHint mostra a lição certa dentro das telas.
import { html, useEffect, useState } from "../vendor/preact-htm.js";
import { LESSONS, TOPICS, lessonById, markRead, readLessons } from "../lib/lessons.js";
import { useStore } from "../lib/store.js";
import { Empty, Icon, Ring } from "../ui/components.js";
import { openAssistant } from "./assistant.js";
import { openGoalForm } from "./planning.js";

const topicName = (t) => TOPICS.find(([k]) => k === t)?.[1] || "";

export function Learn() {
  const { status } = useStore();
  const read = readLessons();
  const next = LESSONS.find((l) => !read.includes(l.id));
  const done = LESSONS.filter((l) => read.includes(l.id)).length;
  return html`<div class="stack learn">
    <div class="grid cols-2">
      <div class="card learn-hero">
        <div class="row" style="gap:16px">
          <${Ring} value=${done} max=${LESSONS.length} size=${72} stroke=${8} label=${`${done}/${LESSONS.length}`} />
          <div class="grow"><h3>Seu progresso</h3><span class="small muted">${done ? `${done} de ${LESSONS.length} lições lidas` : `${LESSONS.length} lições de 2 a 3 minutos`}</span></div>
        </div>
        ${next ? html`<a class="next-lesson" href=${`#/aprender/${next.id}`}>
          <span class="grow"><span class="overline">${done ? "Continue de onde parou" : "Comece por aqui"}</span><b>${next.title}</b>
            <span class="xs">${topicName(next.topic)} · ${next.minutes} min</span></span><span class="go"><${Icon} name="right" /></span></a>`
          : html`<div class="alert info"><${Icon} name="trophy" /><span class="grow">Você leu todas as lições. Volte a elas quando precisar.</span></div>`}
      </div>
      ${status?.ai ? html`<button class="card ask-card" onClick=${() => openAssistant()}>
        <span class="ic"><${Icon} name="chat" /></span>
        <span class="grow"><b>Pergunte sobre o seu dinheiro</b><span class="small muted">O assistente explica seus gastos, orçamento e metas usando só os dados do app.</span></span>
        <${Icon} name="right" /></button>`
        : html`<div class="card ask-card off"><span class="ic"><${Icon} name="chat" /></span>
          <span class="grow"><b>Assistente</b><span class="small muted">Para perguntar sobre os seus dados, defina ANTHROPIC_API_KEY no servidor.</span></span></div>`}
    </div>
    ${TOPICS.map(([key, name, desc]) => {
      const list = LESSONS.filter((l) => l.topic === key);
      const n = list.filter((l) => read.includes(l.id)).length;
      return html`<section class="card" key=${key}>
        <div class="card-head"><div><h3>${name}</h3><span class="small muted">${desc}</span></div><span class="small muted">${n} de ${list.length}</span></div>
        <div class="list">${list.map((l) => html`<a class=${`item lesson-row ${read.includes(l.id) ? "read" : ""}`} key=${l.id} href=${`#/aprender/${l.id}`}>
          <span class="tick">${read.includes(l.id) ? html`<${Icon} name="check" />` : html`<${Icon} name="book" />`}</span>
          <span class="main"><span class="title">${l.title}</span><span class="desc">${l.intro}</span></span>
          <span class="end"><span class="xs muted">${l.minutes} min</span></span></a>`)}</div>
      </section>`;
    })}
    <p class="xs muted">Conteúdo educativo e geral, escrito para o dia a dia. Não é recomendação de investimento nem aconselhamento financeiro individual; para decisões específicas, procure um profissional certificado.</p>
  </div>`;
}

export function Lesson({ id }) {
  const lesson = lessonById(id);
  const [, rerender] = useState(0);
  useEffect(() => { window.scrollTo(0, 0); }, [id]);
  if (!lesson) return html`<${Empty} icon="book" title="Lição não encontrada"><a class="link" href="#/aprender">Ver todas as lições</a><//>`;
  const i = LESSONS.indexOf(lesson);
  const next = LESSONS[i + 1];
  const read = readLessons().includes(lesson.id);
  const act = lesson.action;
  const finish = () => { markRead(lesson.id); rerender((x) => x + 1); location.hash = next ? `#/aprender/${next.id}` : "#/aprender"; };
  return html`<article class="stack lesson" style="max-width:720px">
    <div class="row small muted" style="gap:8px"><span class="chip static">${topicName(lesson.topic)}</span><span>${lesson.minutes} min de leitura</span>
      ${read ? html`<span class="pos">· lida</span>` : null}</div>
    <h2 class="lesson-title">${lesson.title}</h2>
    <p class="lead">${lesson.intro}</p>
    ${lesson.sections.map(([h, p]) => html`<section key=${h}><h3>${h}</h3><p>${p}</p></section>`)}
    <div class="card lime takeaway"><span class="overline">Para levar</span><p>${lesson.takeaway}</p></div>
    <div class="card action-today">
      <span class="ic"><${Icon} name="sparkle" /></span>
      <div class="grow"><span class="overline">Uma ação hoje</span><b>${act.label}</b></div>
      ${act.href ? html`<a class="btn primary sm" href=${act.href} onClick=${() => markRead(lesson.id)}>Fazer agora</a>`
        : html`<button class="btn primary sm" onClick=${() => { markRead(lesson.id); openGoalForm(null, { name: act.goal }); }}>Fazer agora</button>`}
    </div>
    <div class="row" style="justify-content:space-between;gap:12px;flex-wrap:wrap">
      <a class="btn ghost" href="#/aprender"><${Icon} name="left" />Todas as lições</a>
      <button class="btn primary" onClick=${finish}>${next ? html`Concluir e ir para a próxima<${Icon} name="right" />` : "Concluir lição"}</button>
    </div>
  </article>`;
}
