// Financi: casca do app — rotas, menu (lateral no computador, barra inferior no celular), botão "+" e inicialização.
import { html, render, useEffect } from "./vendor/preact-htm.js";
import { onStart } from "./lib/auth.js";
import { useRoute } from "./lib/router.js";
import { closeAllSheets, loadBase, set, toast, useStore } from "./lib/store.js";
import { AccountDetail, AccountsList } from "./pages/accounts.js";
import { CardDetail, CardsList } from "./pages/cards.js";
import { openEntry } from "./pages/entry.js";
import { Home } from "./pages/home.js";
import { Loans } from "./pages/loans.js";
import { Lock } from "./pages/login.js";
import { Budget, Commitments, Goals } from "./pages/planning.js";
import { Reports } from "./pages/reports.js";
import { Access, Categories, Imports, Migration, People, Rules, Settings } from "./pages/settings.js";
import { Transactions } from "./pages/transactions.js";
import { Icon, Loading, PersonSelect, SheetHost, ToastHost } from "./ui/components.js";

const NAV = [
  ["inicio", "Início", "home"],
  ["lancamentos", "Lançamentos", "list"],
  ["contas", "Contas", "wallet"],
  ["planejamento", "Planejamento", "target"],
  ["relatorios", "Relatórios", "chart"],
];

/** A tela da rota atual e o título do topo. */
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
      if (sub === "emprestimos") return ["Contas", html`<${Loans} />`];
      return ["Contas", html`<${AccountsList} />`];
    case "planejamento":
      if (sub === "compromissos") return ["Planejamento", html`<${Commitments} route=${route} />`];
      if (sub === "metas") return ["Planejamento", html`<${Goals} />`];
      return ["Planejamento", html`<${Budget} route=${route} />`];
    case "relatorios": return ["Relatórios", html`<${Reports} route=${route} />`];
    case "ajustes":
      if (sub === "importar") return ["Importar", html`<${Imports} route=${route} />`];
      if (sub === "categorias") return ["Categorias", html`<${Categories} />`];
      if (sub === "regras") return ["Regras", html`<${Rules} />`];
      if (sub === "pessoas") return ["Pessoas", html`<${People} />`];
      if (sub === "acesso") return ["Acesso", html`<${Access} />`];
      if (sub === "migracao") return ["Atualização dos dados", html`<${Migration} />`];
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

function App() {
  const route = useRoute();
  const { ready, accounts, bootError } = useStore();
  const area = route.parts[0] || "inicio";
  const [title, node, back] = screen(route, accounts);
  useEffect(() => { window.scrollTo(0, 0); }, [route.path]);
  useEffect(() => { document.title = area === "inicio" ? "Financi" : `${title} · Financi`; }, [title]);
  return html`<div class="shell">
    <aside class="sidebar">
      <div class="brand">Financi<span>.</span></div>
      <button class="btn primary new" onClick=${() => openEntry()}><${Icon} name="plus" />Novo lançamento</button>
      ${NAV.map(([key, label, icon]) => html`<a href=${`#/${key}`} class=${area === key ? "active" : ""}><${Icon} name=${icon} />${label}</a>`)}
      <span class="spacer"></span>
      <a href="#/ajustes" class=${area === "ajustes" ? "active" : ""}><${Icon} name="settings" />Ajustes</a>
    </aside>
    <div>
      <${Banner} />
      <header class="topbar">
        ${back ? html`<a class="icon-btn" href=${back} aria-label="Voltar"><${Icon} name="left" /></a>` : null}
        <h1>${title}</h1>
        <${PersonSelect} />
        <a class="icon-btn mobile-only" href="#/ajustes" aria-label="Ajustes"><${Icon} name="settings" /></a>
      </header>
      <main class="content">${ready ? node : bootError ? html`<div class="empty"><b>Não foi possível abrir</b>
        <span class="small">${bootError.message}</span><button class="btn" onClick=${() => location.reload()}>Tentar de novo</button></div>` : html`<${Loading} />`}</main>
    </div>
    <nav class="bottomnav" aria-label="Navegação">
      ${NAV.map(([key, label, icon]) => html`<a href=${`#/${key}`} class=${area === key ? "active" : ""} aria-current=${area === key ? "page" : null}>
        <${Icon} name=${icon} />${label === "Planejamento" ? "Planejar" : label}</a>`)}
    </nav>
    <button class="fab" aria-label="Novo lançamento" onClick=${() => openEntry()}><${Icon} name="plus" /></button>
    <${SheetHost} /><${ToastHost} /><${Lock} />
  </div>`;
}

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
