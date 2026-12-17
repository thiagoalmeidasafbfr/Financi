// Ajustes: aparência, perfil e avisos, acesso, pessoas, categorias, regras, importação (OFX, CSV e planilha), backup,
// apagar tudo e relatório da migração.
import { html, useEffect, useRef, useState } from "../vendor/preact-htm.js";
import { api, qs } from "../lib/api.js";
import { BIO_NAME, bioSupported, disableFaceId, enableFaceId, faceIdKey, forgetDevice, hasFaceId, logout } from "../lib/auth.js";
import * as f from "../lib/format.js";
import { changed, getState, openSheet, toast, useData, useStore } from "../lib/store.js";
import {
  AccountSelect, AsyncButton, Badge, CategorySelect, Empty, ErrorBox, Field, Icon, Item, Loading, Seg, Sheet, Switch, confirm,
} from "../ui/components.js";

// ------------------------------------------------------------ tema
const THEME_KEY = "financi-tema";
export function currentTheme() {
  try { const t = localStorage.getItem(THEME_KEY); return t === "light" || t === "dark" ? t : "auto"; } catch { return "auto"; }
}
export function applyTheme(t) {
  try { t === "auto" ? localStorage.removeItem(THEME_KEY) : localStorage.setItem(THEME_KEY, t); } catch { /* navegação privada */ }
  if (t === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
}

export function Settings() {
  const { status, people, categories, profile } = useStore();
  const [theme, setTheme] = useState(currentTheme());
  const { data: report } = useData("/api/migration-report");
  const migrated = report && (report.lancamentos_antes || report.saldos?.length);
  return html`<div class="stack" style="max-width:760px">
    <div class="card"><div class="card-head"><h3>Aparência</h3></div>
      <${Seg} value=${theme} onChange=${(t) => { applyTheme(t); setTheme(t); }} options=${[["auto", "Automático"], ["light", "Claro"], ["dark", "Escuro"]]} />
      <p class="xs muted" style="margin-top:8px">No celular, use “Adicionar à Tela de Início” no navegador para abrir o Financi como app.</p></div>
    <div class="card"><div class="list">
      <${Item} href="#/ajustes/perfil" icon="bell" title="Perfil e avisos" desc=${profileDesc(profile)} />
      <${Item} href="#/ajustes/importar" icon="upload" title="Importar extratos e planilha" desc="OFX ou CSV do banco e do cartão, planilha de planejamento, histórico e desfazer" />
      <${Item} href="#/ajustes/categorias" icon="tag" title="Categorias" desc=${`${categories.length} principais, com subcategorias`} />
      <${Item} href="#/ajustes/regras" icon="sparkle" title="Regras de categorização" desc="Como os lançamentos importados recebem categoria" />
      <${Item} href="#/ajustes/pessoas" icon="user" title="Pessoas" desc=${people.length ? people.map((p) => p.name).join(", ") : "Titulares das contas (para filtrar por pessoa)"} />
      ${status?.auth ? html`<${Item} href="#/ajustes/acesso" icon="face" title="Acesso" desc=${`Senha e ${BIO_NAME}`} />` : null}
      ${migrated ? html`<${Item} href="#/ajustes/migracao" icon="check" title="Atualização dos dados" desc="O que a nova versão converteu e conferiu" />` : null}
    </div></div>
    <div class="card"><div class="list">
      <${Item} href="#/ajustes/backup" icon="download" title="Backup" desc=${lastBackup() ? `Último neste aparelho em ${f.dmy(lastBackup())}` : "Baixar todos os dados num arquivo ou restaurar de um backup"} />
    </div></div>
    <div class="card danger-zone"><div class="list">
      <${Item} href="#/ajustes/apagar" icon="trash" tone="neg" title="Apagar todos os dados" desc="Começar do zero: lançamentos, contas, cartões, orçamentos e metas" />
    </div></div>
    <div class="card small muted stack-sm">
      <span>Categorização por IA: ${status?.ai ? html`<b class="pos">ligada</b>` : "desligada (defina ANTHROPIC_API_KEY no servidor para ligar)"}.</span>
      <span>Banco de dados: ${status?.database === "postgresql" ? "PostgreSQL" : status?.database || "—"}.</span>
    </div>
  </div>`;
}

// ------------------------------------------------------------ perfil e avisos
const profileDesc = (p) => {
  if (!p) return "Seu nome e quais avisos aparecem no sino";
  const off = Object.values(p.avisos).filter((v) => !v).length;
  return `${p.name ? `${p.name} · ` : ""}${off ? `${off} aviso${off > 1 ? "s" : ""} desligado${off > 1 ? "s" : ""}` : "todos os avisos ligados"}`;
};

/** Como chamar você (no "Olá") e quais avisos aparecem no sino. Vale em todos os aparelhos. */
export function Profile() {
  const { profile } = useStore();
  const [name, setName] = useState(profile?.name || "");
  if (!profile) return html`<${Loading} />`;
  const save = async (patch, msg) => {
    await api.put("/api/profile", patch);
    if (msg) toast(msg);
    changed();
  };
  return html`<div class="stack" style="max-width:760px">
    <form class="card form" onSubmit=${(e) => { e.preventDefault(); save({ name }, "Nome salvo"); }}>
      <div class="card-head"><h3>Como quer ser chamado</h3></div>
      <${Field} label="Nome" hint="Aparece no Início: “Olá, …”. Deixe em branco para não usar.">
        <input class="input" value=${name} maxlength="40" onInput=${(e) => setName(e.target.value)} autocomplete="given-name" /><//>
      <div><button class="btn primary">Salvar nome</button></div>
    </form>
    <div class="card">
      <div class="card-head"><div><h3>Avisos no sino</h3><span class="small muted">Lembretes calmos, calculados dos seus dados. Desligue os que não quer ver.</span></div></div>
      <div class="stack-sm">${Object.entries(profile.avisos_nomes).map(([k, label]) => html`<${Switch} key=${k} label=${label}
        checked=${profile.avisos[k]} onChange=${(v) => save({ avisos: { [k]: v } })} />`)}</div>
    </div>
    ${profile.ocultar_primeiros_passos ? html`<div class="card"><div class="list">
      <${Item} icon="check" title="Mostrar os primeiros passos de novo" desc="A lista de começo no Início"
        onClick=${() => save({ ocultar_primeiros_passos: false }, "Primeiros passos de volta no Início")} /></div></div>` : null}
  </div>`;
}

// ------------------------------------------------------------ apagar tudo
/** Apaga a base inteira (com confirmação digitada) e volta ao começo, com as categorias padrão. */
export function Reset() {
  const { data, error } = useData("/api/reset");
  const [word, setWord] = useState("");
  const ready = word.trim().toUpperCase() === "APAGAR";
  const wipe = async () => {
    if (!ready) return toast("Digite APAGAR para confirmar");
    await api.post("/api/reset", { confirmation: word.trim() });
    setWord("");
    toast("Todos os dados foram apagados");
    changed();
    location.hash = "#/inicio";
  };
  const label = { lancamentos: "lançamentos", contas: "contas e cartões", recorrencias: "recorrências e parcelamentos", orcamentos: "limites de orçamento",
    metas: "metas", importacoes: "importações", pessoas: "pessoas" };
  return html`<div class="stack" style="max-width:640px">
    <div class="card danger-zone stack">
      <div class="row nowrap" style="gap:12px;align-items:flex-start"><span class="dot neg"><${Icon} name="alert" /></span>
        <div class="stack-sm"><h2>Isto apaga tudo</h2><p class="muted small">Some de vez: não dá para desfazer. Antes, baixe um backup:
          com ele dá para trazer tudo de volta em Ajustes › Backup.</p>
          <div><${AsyncButton} cls="btn sm" onClick=${downloadBackup}><${Icon} name="download" />Baixar backup antes<//></div></div></div>
      ${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : html`<dl class="kv">
        ${Object.entries(label).filter(([k]) => data[k]).map(([k, l]) => html`<dt>${l}</dt><dd class="money">${f.number(data[k]).replace(/,00$/, "")}</dd>`)}
        ${Object.keys(label).every((k) => !data[k]) ? html`<dt>Nada cadastrado</dt><dd>—</dd>` : null}</dl>`}
      <p class="small">Ficam a senha e o acesso por ${BIO_NAME}. As categorias e as regras de categorização voltam ao padrão
        (as regras que você criou saem).</p>
      <${Field} label="Para confirmar, digite APAGAR"><input value=${word} autocomplete="off" autocapitalize="characters" spellcheck="false"
        onInput=${(e) => setWord(e.target.value)} onKeyDown=${(e) => e.key === "Enter" && ready && wipe()} aria-label="Digite APAGAR" /><//>
      <div class="row"><a class="btn" href="#/ajustes">Cancelar</a>
        <${AsyncButton} cls="btn danger fill" disabled=${!ready} onClick=${wipe}><${Icon} name="trash" />Apagar todos os dados<//></div>
    </div>
  </div>`;
}

// ------------------------------------------------------------ backup
const LAST_BACKUP = "financi-ultimo-backup";
const lastBackup = () => { try { return localStorage.getItem(LAST_BACKUP); } catch { return null; } };
const COUNT_LABEL = { lancamentos: ["lançamento", "lançamentos"], contas: ["conta ou cartão", "contas e cartões"],
  recorrencias: ["recorrência ou parcelamento", "recorrências e parcelamentos"], orcamentos: ["limite de orçamento", "limites de orçamento"],
  metas: ["meta", "metas"], pessoas: ["pessoa", "pessoas"], categorias: ["categoria", "categorias"] };
const describe = (c) => Object.entries(COUNT_LABEL).filter(([k]) => c?.[k]).map(([k, [one, many]]) => `${f.number(c[k]).replace(/,00$/, "")} ${c[k] === 1 ? one : many}`);

/** Baixa o backup completo (o servidor manda compactado; o arquivo salvo é JSON). */
export async function downloadBackup() {
  const data = await api.get("/api/backup");
  const url = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: "application/json" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: `financi-backup-${data.exported_at}.json` });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  try { localStorage.setItem(LAST_BACKUP, f.today()); } catch { /* navegação privada */ }
  toast("Backup baixado");
}

const isGzip = async (file) => { const b = new Uint8Array(await file.slice(0, 2).arrayBuffer()); return b[0] === 0x1f && b[1] === 0x8b; };

/** Lê o arquivo no aparelho para mostrar de quando é e o que tem antes de restaurar. */
async function readBackup(file) {
  let text;
  if (await isGzip(file)) {
    if (!("DecompressionStream" in window)) return { file, data: null };
    text = await new Response(file.stream().pipeThrough(new DecompressionStream("gzip"))).text();
  } else text = await file.text();
  const data = JSON.parse(text);
  if (data?.app !== "financi" || !data.tables) throw new Error("not-backup");
  return { file, data };
}

/** O envio vai compactado (backups grandes passam do limite de upload do servidor). */
async function compressed(file) {
  if (await isGzip(file) || !("CompressionStream" in window)) return file;
  return new Blob([await new Response(file.stream().pipeThrough(new CompressionStream("gzip"))).arrayBuffer()], { type: "application/gzip" });
}

export function Backup() {
  const { data: now } = useData("/api/backup/counts");
  const [picked, setPicked] = useState(null);
  const [word, setWord] = useState("");
  const input = useRef(null);
  const [, rerender] = useState(0);
  const last = lastBackup();
  const pick = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      setPicked(await readBackup(file));
      setWord("");
    } catch {
      setPicked(null);
      toast("Este arquivo não é um backup do Financi");
    }
  };
  const ready = word.trim().toUpperCase() === "RESTAURAR";
  const restore = async () => {
    if (!ready) return toast("Digite RESTAURAR para confirmar");
    const form = new FormData();
    form.append("file", await compressed(picked.file), "backup.json.gz");
    form.append("confirmation", word.trim());
    await api.post("/api/backup/restore", form);
    toast("Backup restaurado");
    setPicked(null);
    changed();
    location.hash = "#/inicio";
  };
  const download = async () => { await downloadBackup(); rerender((x) => x + 1); };
  const when = picked?.data?.exported_at;
  return html`<div class="stack" style="max-width:640px">
    <div class="card stack">
      <div class="row nowrap" style="gap:12px;align-items:flex-start"><span class="dot accent"><${Icon} name="download" /></span>
        <div class="stack-sm"><h2>Baixar backup</h2><p class="muted small">Um arquivo com todos os seus dados: contas e cartões, lançamentos, faturas,
          recorrências e parcelamentos, empréstimos, orçamentos, metas, categorias, regras e perfil. Guarde no computador ou na nuvem.</p></div></div>
      ${now ? html`<p class="small">${describe(now).join(" · ") || "Nada cadastrado ainda."}</p>` : null}
      <div class="row"><${AsyncButton} cls="btn primary" onClick=${download}><${Icon} name="download" />Baixar backup<//>
        <span class="xs muted">${last ? `Último neste aparelho: ${f.dmy(last)}` : "Nenhum backup baixado neste aparelho"}</span></div>
      <p class="xs muted">O acesso (senha e ${BIO_NAME}) não vai no arquivo. Guarde o backup em lugar seguro: ele tem todos os seus dados financeiros.</p>
    </div>

    <div class="card stack">
      <div class="row nowrap" style="gap:12px;align-items:flex-start"><span class="dot"><${Icon} name="upload" /></span>
        <div class="stack-sm"><h2>Restaurar um backup</h2><p class="muted small">Troca todos os dados atuais pelos do arquivo — para voltar a um ponto
          anterior ou levar tudo para outra instalação do Financi.</p></div></div>
      <input ref=${input} type="file" accept=".json,.gz,application/json,application/gzip" hidden onChange=${pick} />
      ${!picked ? html`<div><button class="btn" onClick=${() => input.current?.click()}><${Icon} name="upload" />Escolher arquivo<//></div>`
        : html`<div class="restore-preview stack-sm">
          <b>${when ? `Backup de ${f.dmy(when)}` : picked.file.name}</b>
          ${picked.data ? html`<span class="small muted">${describe(picked.data.counts).join(" · ") || "Backup vazio"}</span>` : null}
          <p class="small warn">Os dados de agora${now ? ` (${describe(now).slice(0, 2).join(", ") || "nada"})` : ""} serão substituídos. Se quiser, baixe um backup deles antes.</p>
          <${Field} label="Para confirmar, digite RESTAURAR"><input value=${word} autocomplete="off" autocapitalize="characters" spellcheck="false"
            onInput=${(e) => setWord(e.target.value)} aria-label="Digite RESTAURAR" /><//>
          <div class="row"><button class="btn" onClick=${() => setPicked(null)}>Cancelar</button>
            <${AsyncButton} cls="btn primary" disabled=${!ready} onClick=${restore}>Restaurar este backup<//></div>
        </div>`}
    </div>
  </div>`;
}

// ------------------------------------------------------------ pessoas
export function People() {
  const { people } = useStore();
  const [name, setName] = useState("");
  const add = async () => {
    if (!name.trim()) return;
    await api.post("/api/people", { name: name.trim() });
    setName("");
    changed();
  };
  const rename = (p) => openSheet((close) => html`<${PersonForm} p=${p} close=${close} />`);
  return html`<div class="stack" style="max-width:640px">
    <div class="card"><p class="small muted" style="margin-bottom:12px">Cada conta e cartão pode ter um titular. No topo, o filtro mostra tudo, só de uma pessoa ou só as contas conjuntas.</p>
      <div class="list">${people.map((p) => html`<${Item} key=${p.id} icon="user" title=${p.name} onClick=${() => rename(p)} />`)}</div>
      <div class="row nowrap" style="margin-top:12px"><input class="input" placeholder="Nome" value=${name} maxlength="80" onInput=${(e) => setName(e.target.value)}
        onKeyDown=${(e) => e.key === "Enter" && add()} aria-label="Nome da pessoa" /><${AsyncButton} cls="btn primary" onClick=${add}>Adicionar<//></div></div></div>`;
}

function PersonForm({ p, close }) {
  const [name, setName] = useState(p.name);
  const save = async () => { await api.put(`/api/people/${p.id}`, { name: name.trim() }); changed(); close(true); };
  const remove = async () => {
    if (!(await confirm({ title: `Remover ${p.name}?`, ok: "Remover", danger: true, message: "As contas dessa pessoa passam a ser conjuntas. Nada é apagado." }))) return;
    await api.del(`/api/people/${p.id}`);
    changed();
    close(true);
  };
  return html`<${Sheet} title="Pessoa" close=${close} foot=${html`<button class="btn danger" onClick=${remove}>Remover</button><${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <${Field} label="Nome"><input value=${name} maxlength="80" onInput=${(e) => setName(e.target.value)} /><//><//>`;
}

// ------------------------------------------------------------ categorias
export function Categories() {
  const { categories } = useStore();
  const [kind, setKind] = useState("despesa");
  const list = categories.filter((c) => c.kind === kind);
  return html`<div class="stack" style="max-width:760px">
    <div class="row between"><${Seg} value=${kind} onChange=${setKind} options=${[["despesa", "Despesas"], ["receita", "Receitas"]]} />
      <button class="btn primary" onClick=${() => openCategory({ kind })}><${Icon} name="plus" />Nova categoria</button></div>
    <div class="card"><div class="list">${list.map((c) => html`<div key=${c.id}>
      <${Item} title=${html`${c.name}${c.active ? "" : html` <${Badge}>arquivada<//>`}`} desc=${`${f.plural(c.uses, "lançamento", "lançamentos")}${c.children.length ? ` · ${c.children.length} subcategorias` : ""}`}
        onClick=${() => openCategory(c)} end=${html`<button class="link" onClick=${(e) => { e.stopPropagation(); openCategory({ kind, parent_id: c.id }); }}>+ sub</button>`} />
      ${c.children.map((k) => html`<div style="padding-left:24px" key=${k.id}><${Item} title=${html`${k.name}${k.active ? "" : html` <${Badge}>arquivada<//>`}`}
        desc=${f.plural(k.uses, "lançamento", "lançamentos")} onClick=${() => openCategory(k)} /></div>`)}
    </div>`)}</div></div>
    <p class="xs muted">Transferências e pagamentos de fatura não têm categoria: não contam como despesa nem receita.</p></div>`;
}

const openCategory = (c) => openSheet((close) => html`<${CategoryForm} c=${c?.id ? c : null} init=${c} close=${close} />`);

function CategoryForm({ c, init, close }) {
  const { categories } = getState();
  const [v, setV] = useState({ name: c?.name || "", kind: c?.kind || init?.kind || "despesa", parent_id: c ? c.parent_id : init?.parent_id ?? null, active: c ? c.active : true });
  const [moveTo, setMoveTo] = useState(null);
  const put = (p) => setV((s) => ({ ...s, ...p }));
  const hasKids = c && categories.find((x) => x.id === c.id)?.children.length;
  const save = async () => {
    if (!v.name.trim()) return toast("Dê um nome");
    const body = { name: v.name.trim(), kind: v.kind, parent_id: v.parent_id, active: v.active };
    if (c) await api.put(`/api/categories/${c.id}`, body);
    else await api.post("/api/categories", body);
    toast("Categoria salva");
    changed();
    close(true);
  };
  const remove = async () => {
    const msg = c.uses || hasKids ? `Os lançamentos, recorrências, limites e regras ${moveTo ? "passam para a categoria escolhida" : "ficam sem categoria"}.${hasKids ? " As subcategorias também saem." : ""}` : "A categoria será excluída.";
    if (!(await confirm({ title: `Excluir ${c.name}?`, danger: true, ok: "Excluir", message: msg }))) return;
    await api.del(`/api/categories/${c.id}${qs({ move_to: moveTo })}`);
    toast("Categoria excluída");
    changed();
    close(true);
  };
  const parents = categories.filter((p) => p.kind === v.kind && p.id !== c?.id);
  return html`<${Sheet} title=${c ? "Editar categoria" : "Nova categoria"} close=${close} foot=${html`
    ${c ? html`<button class="btn danger" onClick=${remove}>Excluir</button>` : null}<${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <div class="form">
      <${Field} label="Nome"><input value=${v.name} maxlength="80" onInput=${(e) => put({ name: e.target.value })} /><//>
      ${!c ? html`<${Seg} full value=${v.kind} onChange=${(kind) => put({ kind, parent_id: null })} options=${[["despesa", "Despesa"], ["receita", "Receita"]]} />` : null}
      ${!hasKids ? html`<${Field} label="Dentro de"><select value=${v.parent_id ?? ""} onChange=${(e) => put({ parent_id: e.target.value ? Number(e.target.value) : null })}>
        <option value="">— é uma categoria principal —</option>${parents.map((p) => html`<option value=${p.id}>${p.name}</option>`)}</select><//>` : null}
      ${c ? html`<${Switch} checked=${v.active} onChange=${(active) => put({ active })} label="Ativa" hint="Arquivada some das listas de escolha; o histórico fica" />
        <${Field} label="Ao excluir, mover os lançamentos para"><${CategorySelect} kind=${v.kind} value=${moveTo} empty="Deixar sem categoria" onChange=${setMoveTo} /><//>` : null}
    </div><//>`;
}

// ------------------------------------------------------------ regras
export function Rules() {
  const { data, error } = useData("/api/rules");
  const [src, setSrc] = useState("minhas");
  const [q, setQ] = useState("");
  const apply = async () => {
    const r = await api.post("/api/rules/apply");
    toast(r.changed ? `${f.plural(r.changed, "lançamento recategorizado", "lançamentos recategorizados")}` : "Nada mudou");
    changed();
  };
  const list = (data || []).filter((r) => (src === "padrao" ? r.source === "padrao" : r.source !== "padrao") && (!q || r.pattern.toLowerCase().includes(q.toLowerCase())));
  return html`<div class="stack" style="max-width:860px">
    <div class="card small muted">Ao importar um extrato, cada lançamento recebe a categoria da primeira regra que combina com a descrição.
      Quando você corrige a categoria de um importado, o app cria uma regra para aquele estabelecimento. As suas têm prioridade sobre as padrão.</div>
    <div class="toolbar"><${Seg} value=${src} onChange=${setSrc} options=${[["minhas", "Suas"], ["padrao", "Padrão"]]} />
      <input class="input search" type="search" placeholder="Buscar" value=${q} onInput=${(e) => setQ(e.target.value)} aria-label="Buscar regra" />
      <${AsyncButton} cls="btn" onClick=${apply}>Aplicar às não revisadas<//>
      <button class="btn primary" onClick=${() => openRule()}><${Icon} name="plus" />Nova regra</button></div>
    <div class="card">${error && !data ? html`<${ErrorBox} error=${error} />` : !data ? html`<${Loading} />` : !list.length ? html`<${Empty}>Nenhuma regra.<//>` : html`<div class="list">
      ${list.map((r) => html`<${Item} key=${r.id} title=${r.pattern} desc=${`${r.match === "exact" ? "igual a" : "contém"} → ${r.transfer ? "Transferência" : r.category || "—"}`}
        end=${r.hits ? html`<span class="xs muted">${f.plural(r.hits, "uso", "usos")}</span>` : null} onClick=${() => openRule(r)} />`)}</div>`}</div>
  </div>`;
}

const openRule = (r = null) => openSheet((close) => html`<${RuleForm} r=${r} close=${close} />`);

function RuleForm({ r, close }) {
  const [v, setV] = useState({ pattern: r?.pattern || "", match: r?.match || "contains", category_id: r?.category_id ?? null, transfer: !!r?.transfer });
  const put = (p) => setV((s) => ({ ...s, ...p }));
  const save = async () => {
    if (!v.pattern.trim()) return toast("Informe o texto");
    if (!v.transfer && !v.category_id) return toast("Escolha a categoria");
    const body = { pattern: v.pattern.trim(), match: v.match, category_id: v.transfer ? null : v.category_id, transfer: v.transfer };
    if (r) await api.put(`/api/rules/${r.id}`, body);
    else await api.post("/api/rules", body);
    toast("Regra salva");
    changed();
    close(true);
  };
  const remove = async () => { await api.del(`/api/rules/${r.id}`); toast("Regra excluída"); changed(); close(true); };
  return html`<${Sheet} title=${r ? "Editar regra" : "Nova regra"} close=${close} foot=${html`
    ${r ? html`<button class="btn danger" onClick=${remove}>Excluir</button>` : null}<${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <div class="form">
      <${Field} label="Quando a descrição" hint="Maiúsculas e acentos não importam"><div class="row nowrap">
        <select class="input" style="width:auto" value=${v.match} onChange=${(e) => put({ match: e.target.value })}><option value="contains">contém</option><option value="exact">é igual a</option></select>
        <input class="input" value=${v.pattern} maxlength="120" placeholder="Ex.: UBER" onInput=${(e) => put({ pattern: e.target.value })} /></div><//>
      <${Switch} checked=${v.transfer} onChange=${(transfer) => put({ transfer })} label="É transferência entre contas" hint="Ex.: pagamento de fatura, aplicação, resgate" />
      ${!v.transfer ? html`<${Field} label="Categoria"><${CategorySelect} value=${v.category_id} empty="Escolha" onChange=${(category_id) => put({ category_id })} /><//>` : null}
    </div><//>`;
}

// ------------------------------------------------------------ acesso
export function Access() {
  const { data: keys, error } = useData("/api/auth/passkeys");
  const [supported, setSupported] = useState(false);
  const [on, setOn] = useState(hasFaceId());
  useEffect(() => { bioSupported().then(setSupported); }, []);
  const mine = faceIdKey();
  const enable = async () => { const m = await enableFaceId(); if (m) toast(m); setOn(hasFaceId()); changed(); };
  const disable = async () => { await disableFaceId(); toast(`${BIO_NAME} desligado. A senha fica salva neste aparelho.`); setOn(false); changed(); };
  const remove = async (k) => {
    if (!(await confirm({ title: "Remover biometria", ok: "Remover", danger: true, message: `${k.label} vai precisar da senha para entrar.` }))) return;
    await api.del(`/api/auth/passkeys/${k.id}`);
    forgetDevice(k.id);
    setOn(hasFaceId());
    changed();
  };
  const out = async () => { if (await confirm({ title: "Sair deste aparelho?", ok: "Sair", message: "Para entrar de novo, vai precisar da senha." })) await logout(); };
  return html`<div class="stack" style="max-width:640px">
    <div class="card stack-sm">
      ${on ? html`<p class="small muted">Este aparelho abre com ${BIO_NAME}. A senha continua valendo se a biometria falhar.</p>
          <div><${AsyncButton} onClick=${disable}>Desligar ${BIO_NAME} neste aparelho<//></div>`
        : supported ? html`<p class="small muted">A senha fica salva neste aparelho. Para mais privacidade, ligue o ${BIO_NAME}: o app passa a pedir a biometria a cada abertura.</p>
          <div><${AsyncButton} cls="btn primary" onClick=${enable}>Abrir com ${BIO_NAME}<//></div>`
        : html`<p class="small muted">A senha fica salva neste aparelho. Este navegador não oferece biometria; no iPhone, use o app instalado pelo Safari.</p>`}
    </div>
    ${error && !keys ? null : keys?.length ? html`<div class="card"><div class="card-head"><h3>Aparelhos com biometria</h3></div><div class="list">
      ${keys.map((k) => html`<${Item} key=${k.id} icon="face" title=${`${k.label}${String(k.id) === mine ? " · este aparelho" : ""}`}
        desc=${`ligado em ${f.dmy(k.created_at.slice(0, 10))}${k.last_used_at ? ` · último uso ${f.dmy(k.last_used_at.slice(0, 10))}` : ""}`}
        end=${html`<button class="btn sm ghost" onClick=${() => remove(k)}>Remover</button>`} />`)}</div></div>` : null}
    <div><button class="btn" onClick=${out}>Sair deste aparelho</button></div>
  </div>`;
}

// ------------------------------------------------------------ importação
const isCsv = (file) => /\.(csv|txt)$/i.test(file.name) || file.type === "text/csv";

export function Imports({ route }) {
  const { people } = useStore();
  const { data: history } = useData("/api/imports");
  const [accountId, setAccountId] = useState(route?.query?.conta ? Number(route.query.conta) : null);
  const [owner, setOwner] = useState(null);
  const [results, setResults] = useState([]);
  const [csvQueue, setCsvQueue] = useState([]);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const upload = async (all) => {
    const csvs = all.filter(isCsv);
    const files = all.filter((x) => !isCsv(x));
    if (csvs.length) setCsvQueue((q) => [...q, ...csvs]);
    if (!files.length) return;
    setBusy(true);
    const out = [];
    for (const file of files) {
      const fd = new FormData();
      fd.append("file", file);
      if (accountId) fd.append("account_id", accountId);
      if (owner) fd.append("owner_id", owner);
      try { out.push({ file: file.name, ...(await api.post("/api/imports/ofx", fd, { quiet: true })) }); }
      catch (e) { out.push({ file: file.name, error: e.message }); }
    }
    setResults((r) => [...out, ...r]);
    setBusy(false);
    changed();
  };
  const csvDone = (result) => {
    if (result) setResults((r) => [result, ...r]);
    setCsvQueue((q) => q.slice(1));
  };
  const undo = async (b) => {
    if (!(await confirm({ title: "Desfazer importação", ok: "Desfazer", danger: true,
      message: `Os ${b.new} lançamentos criados por ${b.filename} saem; os que foram conciliados voltam a ser como eram.` }))) return;
    const r = await api.del(`/api/imports/${b.id}`);
    toast(`Importação desfeita (${f.plural(r.removed, "lançamento removido", "lançamentos removidos")})`);
    changed();
  };
  return html`<div class="stack" style="max-width:860px">
    <div class="card stack">
      <div class="card-head" style="margin:0"><h3>Extrato ou fatura (OFX ou CSV)</h3></div>
      <label class=${`dropzone ${over ? "over" : ""}`} onDragOver=${(e) => { e.preventDefault(); setOver(true); }} onDragLeave=${() => setOver(false)}
        onDrop=${(e) => { e.preventDefault(); setOver(false); upload([...e.dataTransfer.files]); }}>
        <input type="file" accept=".ofx,.OFX,.csv,.CSV,.txt,application/x-ofx,text/csv" multiple onChange=${(e) => { upload([...e.target.files]); e.target.value = ""; }} />
        <${Icon} name="upload" size="28" /><b>${busy ? "Importando…" : "Escolher arquivos OFX ou CSV"}</b><span class="small">ou arraste aqui · extrato da conta e fatura do cartão, vários de uma vez</span>
      </label>
      <div class="grid cols-2">
        <${Field} label="Conta" hint="OFX: reconhecida pelo número que vem no arquivo (na primeira vez é criada). CSV: escolha a conta">
          <${AccountSelect} value=${accountId} empty="Reconhecer pelo arquivo" onChange=${setAccountId} /><//>
        ${people.length ? html`<${Field} label="Titular, se a conta for nova"><select value=${owner ?? ""} onChange=${(e) => setOwner(e.target.value || null)}>
          <option value="">Conjunta</option>${people.map((p) => html`<option value=${p.id}>${p.name}</option>`)}</select><//>` : null}
      </div>
      <p class="xs muted">Lançamentos que já existem são reconhecidos (não duplicam) e os que você lançou à mão são conciliados com os do banco.
        Pode reenviar períodos que se sobrepõem.</p>
    </div>
    ${csvQueue.length ? html`<${CsvPreview} key=${`${csvQueue[0].name}-${csvQueue.length}`} file=${csvQueue[0]} account=${accountId}
      more=${csvQueue.length - 1} done=${csvDone} />` : null}
    ${results.map((r) => html`<${ImportResult} r=${r} />`)}
    <${SheetImport} />
    <div class="card"><div class="card-head"><h3>Histórico</h3></div>
      ${!history ? html`<${Loading} />` : !history.length ? html`<p class="small muted">Nenhuma importação ainda.</p>` : html`<div class="list">
        ${history.map((b) => html`<div class="item" key=${b.id}>
          <span class="dot"><${Icon} name=${b.kind === "planilha" ? "list" : "upload"} /></span>
          <span class="main"><span class="title">${b.filename || "Arquivo"}</span>
            <span class="desc">${[b.account, b.period_start ? `${f.dm(b.period_start)} a ${f.dmy(b.period_end)}` : null, `${b.new} novos`, b.duplicates ? `${b.duplicates} repetidos` : null].filter(Boolean).join(" · ")}</span></span>
          <a class="btn sm ghost" href=${`#/lancamentos?period=tudo&import_id=${b.id}`}>Ver</a>
          <${AsyncButton} cls="btn sm ghost danger" onClick=${() => undo(b)}>Desfazer<//>
        </div>`)}</div>`}</div>
  </div>`;
}

/** CSV: escolher a conta e conferir o que foi entendido do arquivo (colunas, sinais, saldo) antes de importar. */
function CsvPreview({ file, account: initial, more, done }) {
  const { accounts } = useStore();
  const [account, setAccount] = useState(initial);
  const [columns, setColumns] = useState(null);
  const [invert, setInvert] = useState(null);
  const [useBalance, setUseBalance] = useState(true);
  const [p, setP] = useState(null);
  const [error, setError] = useState(null);
  const box = useRef(null);
  const acc = accounts.find((a) => a.id === account);
  useEffect(() => { box.current?.scrollIntoView({ behavior: "smooth", block: "start" }); }, [file]);
  const form = (extra = {}) => {
    const fd = new FormData();
    fd.append("file", file);
    if (account) fd.append("account_id", account);
    if (columns) fd.append("columns", JSON.stringify(columns));
    if (invert !== null && !("invert" in extra)) fd.append("invert", invert);
    for (const [k, v] of Object.entries(extra)) fd.append(k, v);
    return fd;
  };
  useEffect(() => {
    let live = true;
    api.post("/api/imports/csv/preview", form(), { quiet: true })
      .then((r) => { if (live) { setP(r); setError(null); } })
      .catch((e) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [file, account, JSON.stringify(columns), invert]);
  const cols = columns || p?.columns;
  const setCol = (patch) => setColumns({ ...cols, ...patch });
  const split = cols && cols.amount === null;
  const options = (p?.headers || []).map((h, i) => html`<option value=${i}>${i + 1}. ${h}</option>`);
  const pick = (value, onChange, optional) => html`<select value=${value ?? ""} onChange=${(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}>
    ${optional ? html`<option value="">${optional}</option>` : null}${options}</select>`;
  const send = async () => {
    if (!account) return toast("Escolha a conta do extrato");
    const r = await api.post("/api/imports/csv", form({ invert: p.invert, use_balance: useBalance }));
    changed();
    done({ file: file.name, ...r });
  };
  return html`<div class="card stack" ref=${box} style="scroll-margin-top:72px">
    <div class="card-head" style="margin:0"><div><h3>${file.name}</h3><span class="small muted">Extrato em CSV${more ? ` · mais ${more} na fila` : ""}</span></div>
      <${Badge} tone="accent">conferir<//></div>
    <${Field} label="Conta do extrato" hint="O CSV não diz de qual conta é"><${AccountSelect} value=${account} empty="Escolha a conta" onChange=${setAccount} /><//>
    ${error ? html`<div class="alert neg"><${Icon} name="alert" /><span class="grow small">${error}</span></div>` : null}
    ${!p && !error ? html`<${Loading} />` : null}
    ${p ? html`
      <div class="small"><b>${f.plural(p.total, "lançamento", "lançamentos")}</b> de ${f.dmy(p.start)} a ${f.dmy(p.end)}${" · "}entradas <b class="money pos">${f.money(p.entradas)}</b>${" · "}saídas <b class="money">${f.money(p.saidas)}</b>
        ${p.skipped ? html`<span class="muted"> · ${p.skipped} ${p.skipped === 1 ? "linha ignorada" : "linhas ignoradas"} (saldo, total ou sem data)</span>` : null}</div>
      <div class="table-wrap"><table class="t"><thead><tr><th>Data</th><th style="text-align:left">Descrição</th><th>Valor</th></tr></thead>
        <tbody>${p.rows.map((r, i) => html`<tr key=${i}><td>${f.dmy(r.date)}</td><td style="text-align:left;white-space:normal">${r.description}</td>
          <td class=${r.amount > 0 ? "pos" : ""}>${f.money(r.amount)}</td></tr>`)}</tbody></table></div>
      ${p.total > p.rows.length ? html`<p class="xs muted">Mostrando ${p.rows.length} de ${p.total}.</p>` : null}
      <${Switch} checked=${p.invert} onChange=${setInvert} label="Inverter os sinais"
        hint=${p.suggest_invert ? "Sugerido: a fatura traz as compras positivas; aqui elas precisam sair (negativas)" : "Use se as compras aparecem como entradas"} />
      ${p.balance !== null && acc && acc.kind !== "cartao" ? html`<${Switch} checked=${useBalance} onChange=${setUseBalance}
        label=${`Ajustar o saldo da conta para ${f.money(p.balance)}`} hint=${`Último saldo do extrato, em ${f.dmy(p.balance_date)}`} />` : null}
      <details class="more"><summary>Ajustar colunas</summary>
        <div class="form" style="margin-top:12px">
          <div class="grid cols-2">
            <${Field} label="Data">${pick(cols.date, (date) => setCol({ date }))}<//>
            <${Field} label="Descrição">${pick(cols.description[0] ?? null, (d) => setCol({ description: [d, ...cols.description.slice(1)].filter((x) => x !== null) }), "Nenhuma")}<//>
            <${Field} label="Complemento (opcional)">${pick(cols.description[1] ?? null, (d) => setCol({ description: [cols.description[0], d].filter((x) => x !== null && x !== undefined) }), "Nenhum")}<//>
            ${split ? html`<${Field} label="Entradas">${pick(cols.credit, (credit) => setCol({ credit }))}<//>
                <${Field} label="Saídas">${pick(cols.debit, (debit) => setCol({ debit }))}<//>`
              : html`<${Field} label="Valor">${pick(cols.amount, (amount) => setCol({ amount }))}<//>`}
            <${Field} label="Saldo (opcional)">${pick(cols.balance, (balance) => setCol({ balance }), "Nenhuma")}<//>
          </div>
          <${Switch} checked=${split} label="Entradas e saídas em colunas separadas"
            onChange=${(on) => setCol(on ? { amount: null, credit: cols.credit ?? cols.amount, debit: cols.debit ?? cols.amount } : { amount: cols.amount ?? cols.credit ?? cols.debit, credit: null, debit: null })} />
          <p class="xs muted">Separador “${p.delimiter === "\t" ? "tab" : p.delimiter}” · ${p.has_header ? "com cabeçalho" : "sem cabeçalho"} · decimal com “${p.decimal}”.</p>
        </div>
      </details>` : null}
    <div class="row" style="justify-content:flex-end">
      <button class="btn ghost" onClick=${() => done(null)}>Cancelar</button>
      <${AsyncButton} cls="btn primary" disabled=${!p || !account || !!error} onClick=${send}>${p ? `Importar ${f.plural(p.total, "lançamento", "lançamentos")}` : "Importar"}<//>
    </div>
  </div>`;
}

function ImportResult({ r }) {
  if (r.error) return html`<div class="alert neg"><${Icon} name="alert" /><span class="grow"><b>${r.file}</b>: ${r.error}</span></div>`;
  return html`<div class="card stack-sm">
    <div class="row between"><b>${r.account.name}${r.account.created ? html` <${Badge} tone="accent">conta nova<//>` : null}</b>
      <span class="small muted">${f.dmy(r.period[0])} a ${f.dmy(r.period[1])}</span></div>
    <div class="small">${f.plural(r.new, "lançamento novo", "lançamentos novos")}${r.matched ? ` · ${r.matched} conciliados com os lançados à mão` : ""}${r.duplicates ? ` · ${r.duplicates} já importados` : ""}${r.transfers ? ` · ${f.plural(r.transfers, "transferência ligada", "transferências ligadas")}` : ""}</div>
    <div class="small muted">Categorizados: ${r.by_rule} por regra${r.ai_enabled ? `, ${r.by_ai} pela IA` : ""} · ${r.uncategorized} sem categoria</div>
    ${r.opening_adjusted ? html`<div class="small muted">Saldo inicial ajustado para bater com o saldo do banco (${f.money(r.balance)}).</div>` : null}
    ${r.check_card_days ? html`<div class="alert"><${Icon} name="card" /><span class="grow small">Cartão novo: confira o dia de fechamento e de vencimento.</span>
      <a class="btn sm" href=${`#/contas/cartoes/${r.account.id}`}>Conferir</a></div>` : null}
    <div class="row">${r.uncategorized || r.by_rule || r.by_ai ? html`<a class="btn sm" href=${`#/lancamentos?review=1&import_id=${r.import_id}`}>Revisar categorias</a>` : null}
      <a class="btn sm ghost" href=${`#/lancamentos?period=tudo&import_id=${r.import_id}`}>Ver lançamentos</a></div>
  </div>`;
}

function SheetImport() {
  const [mode, setMode] = useState("adicionar");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const send = async (file) => {
    if (!file) return;
    if (mode === "substituir" && !(await confirm({ title: "Substituir", danger: true, ok: "Substituir",
      message: "O que veio de importações anteriores da planilha (recorrências, lançamentos, empréstimos e orçamento) é trocado pelo conteúdo deste arquivo." }))) return;
    setBusy(true);
    const fd = new FormData();
    fd.append("file", file);
    fd.append("mode", mode);
    try { setResult(await api.post("/api/imports/sheet", fd)); changed(); } catch { setResult(null); }
    setBusy(false);
  };
  return html`<div class="card stack">
    <div class="card-head" style="margin:0"><h3>Planilha de planejamento (.xlsx)</h3><a class="btn sm" href="/api/imports/template" download><${Icon} name="download" />Baixar modelo</a></div>
    <p class="small muted">Traga recorrências (salário, aluguel…), lançamentos e compras parceladas, empréstimos e orçamento de uma vez:
      baixe o modelo, preencha no Excel ou Google Planilhas e envie aqui.</p>
    <${Seg} value=${mode} onChange=${setMode} options=${[["adicionar", "Adicionar"], ["substituir", "Substituir a anterior"]]} />
    <label class="dropzone"><input type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange=${(e) => { send(e.target.files[0]); e.target.value = ""; }} />
      <b>${busy ? "Importando…" : "Enviar planilha"}</b></label>
    ${result ? html`<div class="stack-sm small">
      <b>Importado: ${[["recorrentes", "recorrências"], ["lancamentos", "lançamentos"], ["emprestimos", "empréstimos"], ["orcamento", "limites de orçamento"]]
        .filter(([k]) => result[k]).map(([k, l]) => `${result[k]} ${l}`).join(", ") || "nada"}</b>
      ${result.removidos ? html`<span class="muted">${result.removidos} itens da importação anterior removidos.</span>` : null}
      ${result.ignorados ? html`<span class="muted">${result.ignorados} linhas ignoradas.</span>` : null}
      ${result.categorias_criadas?.length ? html`<span class="muted">Categorias criadas: ${result.categorias_criadas.join(", ")}.</span>` : null}
      ${result.avisos?.map((a) => html`<span class="warn">${a}</span>`)}
    </div>` : null}
  </div>`;
}

// ------------------------------------------------------------ relatório da migração
export function Migration() {
  const { data, error } = useData("/api/migration-report");
  if (error && !data) return html`<${ErrorBox} error=${error} />`;
  if (!data) return html`<${Loading} />`;
  const labels = { lancamentos_criados: "Lançamentos criados", faturas: "Faturas", transferencias_ligadas: "Transferências ligadas", parcelas_futuras_cartao: "Parcelas futuras de cartão",
    recorrencias: "Recorrências", previstos_pendentes: "Previstos pendentes", previstos_pagos_a_mao: "Previstos pagos à mão", emprestimos: "Empréstimos",
    acoes_aplicadas: "Ações do Cockpit aplicadas", categorias_pai: "Categorias principais" };
  return html`<div class="stack" style="max-width:760px">
    <div class="card stack-sm"><h3>Atualização dos dados</h3>
      <p class="small muted">${data.lancamentos_antes ? `Feita em ${f.dmy(data.executada_em)}. Nada foi apagado: as tabelas antigas ficaram guardadas no banco.`
        : `Banco criado em ${f.dmy(data.executada_em)}: não havia dados antigos para converter.`}</p>
      <dl class="kv"><dt>Lançamentos antes</dt><dd>${data.lancamentos_antes}</dd><dt>Lançamentos depois</dt><dd>${data.lancamentos_depois}</dd>
        ${Object.entries(labels).filter(([k]) => data[k]).map(([k, l]) => html`<dt>${l}</dt><dd>${data[k]}</dd>`)}</dl></div>
    ${data.saldos?.length ? html`<div class="card"><div class="card-head"><h3>Saldo de cada conta</h3><span class="small muted">tem de ser igual</span></div>
      <div class="table-wrap"><table class="t"><thead><tr><th>Conta</th><th>Antes</th><th>Depois</th><th></th></tr></thead><tbody>
        ${data.saldos.map((s) => html`<tr><td>${s.conta}</td><td>${f.money(s.antes)}</td><td>${f.money(s.depois)}</td><td>${s.antes === s.depois ? html`<span class="pos">✓</span>` : html`<span class="neg">≠</span>`}</td></tr>`)}
      </tbody></table></div></div>` : null}
    ${data.pendente_por_mes?.length ? html`<div class="card"><div class="card-head"><h3>Pendente por mês</h3></div>
      <div class="table-wrap"><table class="t"><thead><tr><th>Mês</th><th>Antes</th><th>Depois</th></tr></thead><tbody>
        ${data.pendente_por_mes.map((s) => html`<tr><td>${f.monthShort(`${s.mes}-01`)}</td><td>${f.money(s.antes)}</td><td>${f.money(s.depois)}</td></tr>`)}
      </tbody></table></div></div>` : null}
    ${data.observacoes?.length ? html`<div class="card stack-sm">${data.observacoes.map((o) => html`<p class="small">${o}</p>`)}</div>` : null}
  </div>`;
}
