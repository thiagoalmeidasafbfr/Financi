// Convite curto para a lição que explica a tela (orçamento, metas, cartões, dívidas, insights).
import { html } from "../vendor/preact-htm.js";
import { lessonById, readLessons } from "../lib/lessons.js";
import { Icon } from "./components.js";

/** A lição certa dentro de uma tela (orçamento, metas, cartões, dívidas…): um convite curto, sem atrapalhar. */
export function LessonHint({ id, why }) {
  const l = lessonById(id);
  if (!l) return null;
  const read = readLessons().includes(id);
  return html`<a class="lesson-hint" href=${`#/aprender/${id}`}>
    <span class="ic"><${Icon} name="book" /></span>
    <span class="grow"><span class="overline">${why || "Por que isso importa"} · ${l.minutes} min</span><b>${l.title}</b></span>
    ${read ? html`<span class="xs pos">lida</span>` : null}<${Icon} name="right" /></a>`;
}
