// Assistente: perguntas sobre o seu dinheiro respondidas com os dados do app. Só existe com ANTHROPIC_API_KEY no
// servidor. A conversa fica guardada neste aparelho; a cada pergunta ela vai inteira, junto com um resumo dos dados
// (contas, mês, orçamento, metas, dívidas, lançamentos recentes), para a IA da Anthropic gerar a resposta.
import { html, useEffect, useRef, useState } from "../vendor/preact-htm.js";
import { api } from "../lib/api.js";
import { getState, openSheet } from "../lib/store.js";
import { Icon, Sheet } from "../ui/components.js";
import { canListen, listen } from "../ui/voice.js";

const KEY = "financi-conversa";
const KEEP = 40; // mensagens guardadas no aparelho
const SEND = 20; // mensagens enviadas a cada pergunta (o servidor também corta)

export const SUGGESTIONS = [
  "Para onde foi meu dinheiro este mês?",
  "Estou gastando mais que no mês passado?",
  "Quanto consigo guardar por mês?",
  "Quais contas vencem nos próximos dias?",
  "Como estão minhas metas?",
  "Qual dívida vale pagar primeiro?",
];

const load = () => { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; } };
const save = (msgs) => { try { localStorage.setItem(KEY, JSON.stringify(msgs.slice(-KEEP))); } catch { /* navegação privada */ } };

/** Abre o assistente; com `question`, já pergunta. */
export const openAssistant = (question) => openSheet((close) => html`<${Assistant} close=${close} question=${question} />`, { wide: true });

// ------------------------------------------------------------ texto da resposta (negrito, listas e parágrafos)
const inline = (s) => s.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
  part.length > 4 && part.startsWith("**") && part.endsWith("**") ? html`<b key=${i}>${part.slice(2, -2)}</b>` : part);

export function Rich({ text }) {
  const blocks = [];
  let list = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const item = line.match(/^(?:[-•*]|\d+[.)])\s+(.*)$/);
    if (item) {
      list ||= { items: [], ordered: /^\d/.test(line) };
      list.items.push(item[1]);
      continue;
    }
    if (list) { blocks.push(list); list = null; }
    if (line) blocks.push({ text: line.replace(/^#+\s*/, ""), head: line.startsWith("#") });
  }
  if (list) blocks.push(list);
  return blocks.map((b, i) => b.items
    ? html`<${b.ordered ? "ol" : "ul"} key=${i}>${b.items.map((t, j) => html`<li key=${j}>${inline(t)}</li>`)}<//>`
    : html`<p key=${i}>${b.head ? html`<b>${inline(b.text)}</b>` : inline(b.text)}</p>`);
}

function personLabel() {
  const { person, people } = getState();
  if (!person || person === "all") return null;
  if (person === "conjunto") return "Conjunto";
  return people.find((p) => String(p.id) === person)?.name || null;
}

function Assistant({ close, question }) {
  const [msgs, setMsgs] = useState(load);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [mic, setMic] = useState(null); // { stop } enquanto ouve
  const end = useRef(null);
  const input = useRef(null);
  const who = personLabel();

  useEffect(() => { end.current?.scrollIntoView({ block: "end", behavior: "smooth" }); }, [msgs.length, busy, error]);
  useEffect(() => {
    if (question) send(question);
    else if (matchMedia("(min-width: 700px)").matches) input.current?.focus();
    return () => mic?.stop();
  }, []);

  async function send(q, base = msgs) {
    q = (q || "").trim();
    if (!q || busy) return;
    const next = [...base, { role: "user", content: q.slice(0, 2000) }];
    setMsgs(next); save(next); setText(""); setError(null); setBusy(true);
    try {
      const { person } = getState();
      const r = await api.post("/api/assistant", { messages: next.slice(-SEND), person: person === "all" ? null : person }, { quiet: true });
      const done = [...next, { role: "assistant", content: r.reply }];
      setMsgs(done); save(done);
    } catch (e) {
      setError(e.message || "O assistente não respondeu agora.");
    } finally {
      setBusy(false);
    }
  }
  const retry = () => {
    const last = msgs.at(-1);
    if (last?.role === "user") send(last.content, msgs.slice(0, -1));
  };
  const reset = () => { setMsgs([]); save([]); setError(null); };
  const speak = async () => {
    if (mic) { mic.stop(); return; }
    try {
      const m = listen({ onText: setText });
      setMic(m);
      const said = await m.done;
      setMic(null);
      if (said) send(said);
    } catch (e) {
      setMic(null);
      setError(e.message);
    }
  };

  const composer = html`<form class="composer" onSubmit=${(e) => { e.preventDefault(); send(text); }}>
    ${canListen() ? html`<button type="button" class=${`icon-btn mic ${mic ? "on" : ""}`} onClick=${speak}
      aria-label=${mic ? "Parar de ouvir" : "Falar a pergunta"}><${Icon} name="mic" /></button>` : null}
    <textarea ref=${input} class="input" rows="1" maxlength="2000" placeholder=${mic ? "Ouvindo…" : "Pergunte sobre o seu dinheiro"} value=${text}
      onInput=${(e) => setText(e.target.value)}
      onKeyDown=${(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }}></textarea>
    <button class="btn primary send" disabled=${busy || !text.trim()} aria-label="Enviar"><${Icon} name="send" /></button>
  </form>`;

  return html`<${Sheet} title="Assistente" close=${close} foot=${composer}>
    <div class="chat">
      <div class="chat-top">
        ${who ? html`<span class="chip static">Olhando só: ${who}</span>` : html`<span class="chip static">Todas as contas</span>`}
        ${msgs.length ? html`<button class="link" onClick=${reset}>Nova conversa</button>` : null}
      </div>
      ${msgs.length ? null : html`<div class="chat-intro">
        <span class="ic"><${Icon} name="chat" /></span>
        <b>O que você quer saber?</b>
        <span class="small muted">Respondo com base nos seus lançamentos, contas, orçamento, metas e dívidas — sem inventar números.</span>
        <div class="chips">${SUGGESTIONS.map((s) => html`<button class="chip" key=${s} onClick=${() => send(s)}>${s}</button>`)}</div>
      </div>`}
      ${msgs.map((m, i) => html`<div class=${`bubble ${m.role}`} key=${i}>
        ${m.role === "assistant" ? html`<${Rich} text=${m.content} />` : m.content}</div>`)}
      ${busy ? html`<div class="bubble assistant typing" aria-label="Pensando"><i></i><i></i><i></i></div>` : null}
      ${error ? html`<div class="alert neg"><${Icon} name="alert" /><span class="grow">${error}</span>
        ${msgs.at(-1)?.role === "user" ? html`<button class="link" onClick=${retry}>Tentar de novo</button>` : null}</div>` : null}
      <p class="xs muted chat-note">Suas perguntas e um resumo dos seus dados vão para a IA da Anthropic para gerar a resposta; a conversa fica só neste aparelho. Respostas educativas, não são aconselhamento financeiro regulado.</p>
      <div ref=${end}></div>
    </div>
  <//>`;
}
