// Planilha: importar despesas e receitas (e, em Ajustes, o planejamento todo) com prévia — o que entra, o que já está
// no app e o que mudou — e exportar no mesmo formato, para editar, acrescentar linhas e importar de volta.
import { html, useState } from "../vendor/preact-htm.js";
import { api } from "../lib/api.js";
import * as f from "../lib/format.js";
import { changed, openSheet, toast } from "../lib/store.js";
import { AsyncButton, Icon, Item, Loading, Seg, Sheet, Switch, confirm } from "../ui/components.js";

const ACCEPT = ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const PARTS = [["lancamentos", "lançamento", "lançamentos"], ["recorrentes", "recorrência", "recorrências"],
  ["emprestimos", "empréstimo", "empréstimos"], ["orcamento", "limite de orçamento", "limites de orçamento"]];
const SHOW = 6;

const created = (r) => PARTS.reduce((n, [k]) => n + (r[k] || 0), 0);
const describe = (r) => PARTS.filter(([k]) => r[k]).map(([k, one, many]) => f.plural(r[k], one, many));
const doneText = (r) => [
  created(r) ? `${created(r) === 1 ? "Entrou" : "Entraram"} ${describe(r).join(", ")}.` : "Nada novo entrou.",
  r.atualizados ? `${f.plural(r.atualizados, "lançamento atualizado", "lançamentos atualizados")}.` : null,
  r.ignorados ? `${f.plural(r.ignorados, "linha já estava", "linhas já estavam")} no app.` : null,
].filter(Boolean).join(" ");

/** Escolher a planilha → prévia (nada gravado) → adicionar (e, se pedir, atualizar as alteradas) → desfazer. */
export function SheetImporter({ planning = false, close }) {
  const [file, setFile] = useState(null);
  const [p, setP] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [replace, setReplace] = useState(false);
  const [update, setUpdate] = useState(false);
  const [done, setDone] = useState(null);
  const [over, setOver] = useState(false);

  const form = (picked, mode) => {
    const fd = new FormData();
    fd.append("file", picked);
    fd.append("mode", mode);
    return fd;
  };
  const look = async (picked, substituir = replace) => {
    if (!picked) return;
    setFile(picked);
    setP(null);
    setError(null);
    setDone(null);
    setUpdate(false);
    setLoading(true);
    try { setP(await api.post("/api/imports/sheet/preview", form(picked, substituir ? "substituir" : "adicionar"), { quiet: true })); }
    catch (e) { setError(e.message); }
    setLoading(false);
  };
  const reset = () => { setFile(null); setP(null); setError(null); };
  const mode = replace ? "substituir" : update ? "atualizar" : "adicionar";
  const adds = p ? created(p) : 0;
  const altered = p ? p.alterados + p.atualizados : 0; // na prévia de "substituir" as alteradas já contam como atualizadas
  const changes = replace || update ? altered : 0;
  const send = async () => {
    if (replace && !(await confirm({ title: "Substituir", danger: true, ok: "Substituir",
      message: "O que veio de importações anteriores da planilha e ainda está pendente (recorrências, lançamentos, empréstimos e orçamento) é trocado pelo conteúdo deste arquivo." }))) return;
    const r = await api.post("/api/imports/sheet", form(file, mode));
    changed();
    setDone(r);
    reset();
    const said = [...describe(r), r.atualizados ? f.plural(r.atualizados, "atualizado", "atualizados") : null].filter(Boolean);
    toast(said.length ? `Importado: ${said.join(", ")}` : "Nada novo para importar");
  };
  const undo = async () => {
    const r = await api.del(`/api/imports/${done.import_id}`);
    changed();
    toast(`Importação desfeita (${f.plural(r.removed, "lançamento removido", "lançamentos removidos")})`);
    setDone(null);
  };
  const label = !p ? "" : adds && changes ? `Adicionar ${adds} e atualizar ${changes}`
    : adds ? `Adicionar ${p.lancamentos === adds ? f.plural(adds, "lançamento", "lançamentos") : f.plural(adds, "item", "itens")}`
      : changes ? `Atualizar ${f.plural(changes, "lançamento", "lançamentos")}` : "Nada novo para adicionar";

  return html`<div class="stack sheet-import">
    ${done ? html`<div class="alert info"><${Icon} name="check" /><span class="grow small"><b>Pronto.</b>${" "}${doneText(done)}</span></div>
      <div class="row">
        ${done.import_id ? html`<a class="btn sm" href=${`#/lancamentos?period=tudo&import_id=${done.import_id}`} onClick=${() => close?.()}>Ver o que entrou</a>
          <${AsyncButton} cls="btn sm ghost" onClick=${undo}>Desfazer<//>` : null}
        <button class="btn sm ghost" onClick=${() => setDone(null)}>Importar outra</button></div>`

    : !file ? html`
      <p class="small muted">${planning
        ? "Traga recorrências (salário, aluguel…), lançamentos e compras parceladas, empréstimos e orçamento de uma vez: baixe o modelo, preencha no Excel ou Google Planilhas e envie aqui."
        : "Cada linha é uma despesa ou receita. Vale o modelo, uma planilha exportada daqui (com linhas novas no fim) ou a sua própria, com colunas Data, Descrição e Valor."}
        ${" "}Antes de gravar, você confere o que vai entrar.</p>
      ${planning ? html`<${Seg} value=${replace ? "substituir" : "adicionar"} onChange=${(v) => setReplace(v === "substituir")}
        options=${[["adicionar", "Adicionar"], ["substituir", "Substituir a anterior"]]} />` : null}
      <label class=${`dropzone ${over ? "over" : ""}`} onDragOver=${(e) => { e.preventDefault(); setOver(true); }} onDragLeave=${() => setOver(false)}
        onDrop=${(e) => { e.preventDefault(); setOver(false); look(e.dataTransfer.files[0]); }}>
        <input type="file" accept=${ACCEPT} aria-label="Escolher planilha" onChange=${(e) => { look(e.target.files[0]); e.target.value = ""; }} />
        <${Icon} name="upload" size="28" /><b>Escolher planilha (.xlsx)</b><span class="small">ou arraste aqui · Excel ou Google Planilhas (Arquivo → Baixar → .xlsx)</span>
      </label>
      <div class="row"><a class="btn sm ghost" href="/api/imports/template" download><${Icon} name="download" />Baixar modelo</a></div>`

    : html`<div class="row between nowrap"><b class="small" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${file.name}</b>
        <button class="btn sm ghost" onClick=${reset}>Trocar arquivo</button></div>
      ${loading ? html`<${Loading} />` : null}
      ${error ? html`<div class="alert neg"><${Icon} name="alert" /><span class="grow small">${error}</span></div>` : null}
      ${p ? html`
        <div class="import-counts">
          <div><b>${adds}</b><span>${adds === 1 ? "novo" : "novos"}</span></div>
          <div><b>${p.ignorados}</b><span>já no app</span></div>
          <div class=${altered ? "warn" : ""}><b>${altered}</b><span>${altered === 1 ? "alterado" : "alterados"}</span></div>
          ${p.removidos ? html`<div><b>${p.removidos}</b><span>saem</span></div>` : null}
        </div>
        ${adds && describe(p).length > 1 ? html`<p class="small muted">${describe(p).join(" · ")}</p>` : null}
        ${!adds && !altered && !p.removidos ? html`<p class="small muted">Tudo o que está nesta planilha já está no app.</p>` : null}
        ${p.novos.length ? html`<div><div class="overline" style="margin-bottom:4px">Vão entrar</div><div class="list compact">
          ${p.novos.slice(0, SHOW).map((n) => html`<${Item} key=${n.linha} title=${n.descricao}
            desc=${[f.dmy(n.data), n.categoria || "sem categoria", n.conta, n.parcelas ? `em ${n.parcelas}x` : null].filter(Boolean).join(" · ")}
            end=${html`<span class=${`money ${n.valor > 0 ? "pos" : ""}`}>${f.signed(n.valor)}</span>`} />`)}
          </div>${p.lancamentos > SHOW ? html`<p class="xs muted" style="margin-top:4px">e mais ${p.lancamentos - SHOW}</p>` : null}</div>` : null}
        ${p.mudancas.length ? html`<div><div class="overline" style="margin-bottom:4px">Mudaram na planilha</div><div class="list compact">
          ${p.mudancas.slice(0, SHOW).map((m) => html`<${Item} key=${m.linha} icon="edit" title=${`${m.descricao} · ${f.dm(m.data)}`} desc=${m.mudou.join(" · ")} />`)}
          </div>${altered > SHOW ? html`<p class="xs muted" style="margin-top:4px">e mais ${altered - SHOW}</p>` : null}
          ${replace ? null : html`<${Switch} checked=${update} onChange=${setUpdate} label=${`Atualizar no app ${altered === 1 ? "o alterado" : `os ${altered} alterados`}`}
            hint="Sem isso, só entram as linhas novas e o que já está no app fica como está." />`}</div>` : null}
        ${p.avisos.length ? html`<details class="import-warnings"><summary class="small warn">${f.plural(p.avisos.length, "aviso", "avisos")}</summary>
          <ul class="small">${p.avisos.slice(0, 30).map((a) => html`<li>${a}</li>`)}</ul>
          ${p.avisos.length > 30 ? html`<p class="xs muted">e mais ${p.avisos.length - 30}</p>` : null}</details>` : null}
        <div class="row">
          <${AsyncButton} cls="btn primary" disabled=${!adds && !changes} onClick=${send}>${label}<//>
          <button class="btn ghost" onClick=${reset}>Cancelar</button></div>` : null}`}
  </div>`;
}

/** Folha de importação aberta pela tela de Lançamentos. */
export const openSheetImport = () => openSheet((close) => html`<${Sheet} title="Importar planilha" close=${close}>
  <${SheetImporter} close=${close} />
  <div class="list" style="margin-top:16px">
    <${Item} icon="bank" title="Extrato do banco ou fatura (OFX ou CSV)" desc="Em Ajustes › Importar: concilia com o que você já lançou"
      href="#/ajustes/importar" onClick=${() => close()} />
  </div><//>`, { wide: true });

/** Exportar os lançamentos do filtro atual: planilha (volta pela importação) ou CSV (análise). */
export const openExport = ({ xlsx, csv, what }) => openSheet((close) => html`<${Sheet} title="Exportar lançamentos" close=${close}>
  <p class="small muted" style="margin-bottom:12px">${what}</p>
  <div class="list">
    <a class="item" href=${xlsx} download onClick=${() => close()}><span class="dot accent"><${Icon} name="grid" /></span>
      <span class="main"><span class="title">Planilha do Excel (.xlsx)</span>
        <span class="desc">Formato da importação: edite, acrescente linhas e importe de volta</span></span></a>
    <a class="item" href=${csv} download onClick=${() => close()}><span class="dot"><${Icon} name="download" /></span>
      <span class="main"><span class="title">CSV</span><span class="desc">Para análise em outra ferramenta; inclui transferências.</span></span></a>
  </div><//>`);
