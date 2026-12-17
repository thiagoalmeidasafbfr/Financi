// Sino de avisos: lembretes calmos calculados dos dados (orçamento a 75%, vencimentos, atrasos, metas, fim do mês…).
// O aparelho guarda quais avisos já viu (some o pontinho) e quais dispensou; quando a situação muda, o aviso volta.
import { html, useState } from "../vendor/preact-htm.js";
import { useData, useStore, withPerson, openSheet } from "../lib/store.js";
import { Empty, Icon, Sheet } from "./components.js";

const SEEN = "financi-avisos-vistos";
const HIDDEN = "financi-avisos-dispensados";
const read = (k) => { try { return JSON.parse(localStorage.getItem(k)) || []; } catch { return []; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* navegação privada */ } };

export function Bell() {
  const { person } = useStore();
  const { data } = useData(withPerson("/api/notifications", person));
  const [, rerender] = useState(0);
  const all = data || [];
  const hidden = read(HIDDEN);
  const items = all.filter((n) => !hidden.includes(n.id));
  const seen = read(SEEN);
  const fresh = items.filter((n) => !seen.includes(n.id)).length;
  const open = () => {
    write(SEEN, all.map((n) => n.id)); // só os atuais: a lista não cresce
    write(HIDDEN, hidden.filter((id) => all.some((n) => n.id === id)));
    rerender((x) => x + 1);
    openSheet((close) => html`<${BellSheet} items=${items} close=${() => { close(); rerender((x) => x + 1); }} />`);
  };
  return html`<button class="icon-btn bell" onClick=${open} aria-label=${fresh ? `Avisos: ${fresh} novo${fresh > 1 ? "s" : ""}` : "Avisos"}>
    <${Icon} name="bell" />${fresh ? html`<i class="bell-dot"></i>` : null}</button>`;
}

function BellSheet({ items: initial, close }) {
  const [items, setItems] = useState(initial);
  const dismiss = (n) => {
    write(HIDDEN, [...read(HIDDEN), n.id]);
    setItems(items.filter((x) => x.id !== n.id));
  };
  return html`<${Sheet} title="Avisos" close=${close} foot=${html`<a class="btn ghost" href="#/ajustes/perfil"><${Icon} name="settings" />Escolher avisos</a>`}>
    ${items.length ? html`<div class="bell-list">${items.map((n) => html`<div class=${`nudge bell-item ${n.tone}`} key=${n.id}>
      <span class="ic"><${Icon} name=${n.icon} /></span>
      <div class="body"><b>${n.title}</b><span class="small muted">${n.text}</span>
        <div class="actions"><a class="btn sm primary" href=${n.href}>${n.action}</a>
          <button class="btn sm ghost" onClick=${() => dismiss(n)}>Dispensar</button></div></div>
    </div>`)}</div>`
      : html`<${Empty} icon="check" title="Tudo em dia">Quando algo pedir atenção — uma conta vencendo, um orçamento perto do limite, uma meta atingida — aparece aqui.<//>`}
  <//>`;
}
