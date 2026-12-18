// Financi: casca do app — rotas, menu (lateral no computador, barra flutuante com o "+" no celular) e inicialização.
import { html, render, useEffect } from "./vendor/preact-htm.js";
import { onStart } from "./lib/auth.js";
import * as f from "./lib/format.js";
import { useRoute } from "./lib/router.js";
import { closeAllSheets, loadBase, set, toast, useStore } from "./lib/store.js";
import { AccountDetail, AccountsList } from "./pages/accounts.js";
import { CardDetail, CardsList } from "./pages/cards.js";
import { openEntry } from "./pages/entry.js";
import { Home } from "./pages/home.js";
import { Learn, Lesson } from "./pages/learn.js";
import { Loans } from "./pages/loans.js";
import { Lock } from "./pages/login.js";
import { MonthGrid } from "./pages/monthgrid.js";
import { Budget, Commitments, GoalDetail, Goals } from "./pages/planning.js";
import { Reports } from "./pages/reports.js";
import { Access, Backup, Categories, Imports, Migration, People, Profile, Reset, Rules, Settings } from "./pages/settings.js";
import { Transactions } from "./pages/transactions.js";
import { Bell } from "./ui/bell.js";
import { Icon, Loading, PersonSelect, SheetHost, ToastHost } from "./ui/components.js";

// menu lateral (computador) e barra inferior (celular: quatro destinos e o + no meio)
const NAV = [
  ["inicio", "Início", "home"],
  ["lancamentos", "Lançamentos", "list"],
  ["contas", "Contas", "wallet"],
  ["consignados", "Consignados", "loan"],
  ["planejamento", "Planejamento", "target"],
  ["relatorios", "Relatórios", "chart"],
  ["aprender", "Aprender", "book"],
];
const TABS = [["inicio", "Início", "home"], ["lancamentos", "Lançamentos", "list"], null, ["planejamento", "Planejar", "target"], ["relatorios", "Relatórios", "chart"]];

/** A tela da rota atual: [título, conteúdo, voltar, subtítulo]. */
function screen(route, accounts) {
  const [area = "inicio", sub, id] = route.parts;
  const num = (v) => Number(v) || 0;
  const name = (aid) => accounts.find((a) => a.id === aid)?.name;
  switch (area) {
    case "lancamentos": return ["Lançamentos", html`<${Transactions} route=${route} />`];
    case "contas":
      if (sub === "conta") return [name(num(id)) || "Conta", html`<${AccountDetail} id=${num(id)} route=${route} />`, "#/contas"];
      if (sub === "cartoes" && id) return [name(num(id)) || "Cartão", html`<${CardDetail} id=${num(id)} route=${route} />`, "#/contas/cartoes"];
      if (sub === "cartoes") return ["Contas", html`<${CardsList} />`];
      if (sub === "emprestimos") return ["Consignados", html`<${Loans} />`]; // endereço antigo
      return ["Contas", html`<${AccountsList} />`];
    case "consignados": return ["Consignados", html`<${Loans} />`];
    case "planejamento":
      if (sub === "orcamento") return ["Planejamento", html`<${Budget} route=${route} />`];
      if (sub === "compromissos") return ["Planejamento", html`<${Commitments} route=${route} />`];
      if (sub === "metas" && id) return ["Meta", html`<${GoalDetail} id=${num(id)} />`, "#/planejamento/metas"];
      if (sub === "metas") return ["Planejamento", html`<${Goals} route=${route} />`];
      return ["Planejamento", html`<${MonthGrid} route=${route} />`];
    case "relatorios": return ["Relatórios", html`<${Reports} route=${route} />`];
    case "aprender":
      if (sub) return ["Aprender", html`<${Lesson} id=${sub} />`, "#/aprender"];
      return ["Aprender", html`<${Learn} />`];
    case "ajustes":
      if (sub === "importar") return ["Importar", html`<${Imports} route=${route} />`, "#/ajustes"];
      if (sub === "categorias") return ["Categorias", html`<${Categories} />`, "#/ajustes"];
      if (sub === "regras") return ["Regras", html`<${Rules} />`, "#/ajustes"];
      if (sub === "pessoas") return ["Pessoas", html`<${People} />`, "#/ajustes"];
      if (sub === "acesso") return ["Acesso", html`<${Access} />`, "#/ajustes"];
      if (sub === "migracao") return ["Atualização dos dados", html`<${Migration} />`, "#/ajustes"];
      if (sub === "apagar") return ["Apagar dados", html`<${Reset} />`, "#/ajustes"];
      if (sub === "backup") return ["Backup", html`<${Backup} />`, "#/ajustes"];
      if (sub === "perfil") return ["Perfil e avisos", html`<${Profile} />`, "#/ajustes"];
      return ["Ajustes", html`<${Settings} />`];
    default: return ["Início", html`<${Home} />`];
  }
}

function Banner() {
  const { status } = useStore();
  if (!status?.hosted) return null;
  const warn = [];
  if (!status.auth) warn.push("Este endereço está público e sem senha: qualquer pessoa com o link vê seus dados. Defina FINANCI_PASSWORD no Vercel e faça um novo deploy.");
  if (status.database === "sqlite") warn.push("DATABASE_URL não está definida: os dados não ficam salvos. Configure a connection string do Neon no Vercel.");
  return warn.map((w) => html`<div class="banner">${w}</div>`);
}

/** "Olá, Ana": o nome do perfil, ou a pessoa escolhida no filtro (ou a única cadastrada). */
function greeting(people, person, profile) {
  const p = people.find((x) => String(x.id) === person) || (people.length === 1 ? people[0] : null);
  const name = person !== "all" && p ? p.name : profile?.name || p?.name;
  return name ? `Olá, ${name.split(" ")[0]}` : "Olá";
}

function App() {
  const route = useRoute();
  const { ready, accounts, people, person, profile, bootError } = useStore();
  const area = route.parts[0] || "inicio";
  const [title, node, back, sub] = screen(route, accounts);
  const home = area === "inicio";
  // o Mês a mês é uma planilha: usa a largura toda da tela (as outras telas ficam numa coluna confortável de ler)
  const wide = area === "planejamento" && !["orcamento", "compromissos", "metas"].includes(route.parts[1]);
  useEffect(() => { window.scrollTo(0, 0); }, [route.path]);
  useEffect(() => { document.title = home ? "Financi" : `${title} · Financi`; }, [title]);
  return html`<div class="shell">
    <aside class="sidebar">
      <a class="brand" href="#/inicio"><i>F</i>Financi</a>
      <button class="btn primary new" onClick=${() => openEntry()}><${Icon} name="plus" />Novo lançamento</button>
      ${NAV.map(([key, label, icon]) => html`<a href=${`#/${key}`} class=${`nav ${area === key ? "active" : ""}`}
        aria-current=${area === key ? "page" : null}><${Icon} name=${icon} />${label}</a>`)}
      <span class="spacer"></span>
      <a href="#/ajustes" class=${`nav ${area === "ajustes" ? "active" : ""}`}><${Icon} name="settings" />Ajustes</a>
    </aside>
    <div class=${wide ? "wide" : ""}>
      <${Banner} />
      <header class="topbar">
        ${back ? html`<a class="icon-btn back" href=${back} aria-label="Voltar"><${Icon} name="left" /></a>` : null}
        <div class="heading">
          ${home ? html`<span class="date">${cap(f.longDate(f.today()))}</span>` : null}
          <h1>${home ? greeting(people, person, profile) : title}</h1>
          ${sub ? html`<span class="sub">${sub}</span>` : null}
        </div>
        <div class="top-actions">
          ${area === "ajustes" || area === "aprender" ? null : html`<${PersonSelect} />`}
          ${ready ? html`<${Bell} />` : null}
          ${area === "ajustes" ? null : html`<a class="icon-btn mobile-only" href="#/ajustes" aria-label="Ajustes"><${Icon} name="settings" /></a>`}
        </div>
      </header>
      <main class="content">${ready ? node : bootError ? html`<div class="empty"><b>Não foi possível abrir</b>
        <span class="small">${bootError.message}</span><button class="btn" onClick=${() => location.reload()}>Tentar de novo</button></div>` : html`<${Loading} />`}</main>
    </div>
    <nav class="tabbar" aria-label="Navegação">
      ${TABS.map((t) => (t ? html`<a href=${`#/${t[0]}`} class=${area === t[0] ? "active" : ""} aria-current=${area === t[0] ? "page" : null}>
        <${Icon} name=${t[2]} /><span>${t[1]}</span></a>`
        : html`<button class="add" aria-label="Novo lançamento" onClick=${() => openEntry()}><${Icon} name="plus" /></button>`))}
    </nav>
    <${SheetHost} /><${ToastHost} /><${Lock} />
  </div>`;
}

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

// mudar de tela fecha as folhas abertas (ex.: um link dentro de uma folha)
window.addEventListener("hashchange", closeAllSheets);

async function boot() {
  await onStart();
  render(html`<${App} />`, document.getElementById("app"));
  try {
    await loadBase();
  } catch (e) {
    set({ bootError: e });
  }
}

// a casca do app fica guardada no aparelho (abre sem esperar o servidor); avisa quando há versão nova
if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
  navigator.serviceWorker.register("/sw.js").catch(() => { /* sem service worker: funciona igual, só mais lento */ });
  navigator.serviceWorker.addEventListener("message", (e) => {
    if (e.data?.type === "updated") toast("Nova versão do Financi", { label: "Atualizar", run: () => location.reload() });
  });
}

boot();
