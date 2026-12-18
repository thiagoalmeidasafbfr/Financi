// Mês a mês: onde cada linha fica. Tocar no nome de uma linha abre as ações dela (abrir, mover, excluir).
// Os grupos da pessoa são seções novas da tabela ou subgrupos dentro de uma seção (com subtotal); mudar uma linha
// de lugar não mexe nos lançamentos, só em onde ela aparece e soma.
import { html, useState } from "../vendor/preact-htm.js";
import { api } from "../lib/api.js";
import * as f from "../lib/format.js";
import { changed, openSheet, toast } from "../lib/store.js";
import { AsyncButton, Field, Icon, Item, Sheet, confirm } from "../ui/components.js";

export const SECTION_TITLES = {
  entradas: "Entradas", fixas: "Contas fixas", parcelas: "Parcelas e empréstimos", agendadas: "Contas agendadas", dia_a_dia: "Gastos do dia a dia",
};
const flowOf = (row) => (row.home === "entradas" ? "entrada" : "saida");
const flowOfPlace = (where) => (where.startsWith("own:") ? where.slice(4) : where === "entradas" ? "entrada" : "saida");

/** Todas as linhas da tabela, com a seção em que aparecem. */
const allRows = (data) => data.sections.flatMap((s) => s.rows.map((r) => ({ ...r, sectionKey: s.key })));

/** “Parcelas e empréstimos › Cartão C6”, ou só o nome da seção. */
export function placeName(data, sectionKey, groupId) {
  const s = data.sections.find((x) => x.key === sectionKey);
  if (!s) return "";
  const g = groupId && s.groups.find((x) => x.id === groupId);
  return g ? `${s.title} › ${g.name}` : s.title;
}

/** Ações da linha: abrir (recorrência, lançamentos ou extrato), mover para outra seção ou grupo, excluir. */
export const openRowSheet = (props) => openSheet((close) => html`<${RowSheet} ...${props} close=${close} />`);

function RowSheet({ row, sectionKey, data, hint, open, openLabel, remove, close }) {
  const [busy, setBusy] = useState(false);
  const flow = flowOf(row);
  const isHere = (s, g) => (g ? row.group_id === g.id : s.custom ? row.group_id === s.group_id : sectionKey === s.key && !row.group_id);
  const move = async (dest, name) => {
    if (busy) return;
    setBusy(true);
    try {
      await api.put("/api/planning/grid/place", { key: row.key, ...dest });
      toast(`${row.label} agora em ${name}`);
      changed();
      close(true);
    } catch { setBusy(false); }
  };
  const target = (s, g) => {
    const here = isHere(s, g);
    const dest = g ? { group_id: g.id } : s.custom ? { group_id: s.group_id } : { section: s.key };
    const name = g ? g.name : s.title;
    return html`<${Item} icon=${g ? "tag" : s.custom ? "list" : "grid"} tone=${here ? "accent" : ""} title=${name}
      desc=${here ? "Está aqui" : g ? `Dentro de ${s.title}` : s.custom ? "Seu grupo" : s.key === row.home ? "Lugar automático" : null}
      end=${here ? html`<${Icon} name="check" />` : undefined} onClick=${() => !here && move(dest, name)} />`;
  };
  return html`<${Sheet} title=${row.label} close=${close}>
    <div class="stack">
      <p class="small muted">${hint ? `${hint} · ` : ""}em ${placeName(data, sectionKey, row.group_id)}</p>
      <div class="row">
        <button class="btn" onClick=${() => { close(); open(); }}>${openLabel}</button>
        ${remove ? html`<button class="btn" style="color:var(--neg)" onClick=${() => { close(); remove(); }}><${Icon} name="trash" />Excluir</button>` : null}
      </div>
      <h3>Mover para</h3>
      <div class="list compact move-list" aria-busy=${busy}>
        ${data.sections.filter((s) => s.flow === flow).map((s) => html`${target(s)}${s.groups.map((g) => html`<div class="sub">${target(s, g)}</div>`)}`)}
        <${Item} icon="plus" title="Novo grupo…" desc="Uma seção nova ou um subgrupo dentro de uma seção"
          onClick=${() => { close(); openGroupSheet({ data, keys: [row.key], flow }); }} />
      </div>
      <p class="xs muted">Mudar de lugar não altera os lançamentos: só onde a linha aparece e soma na tabela.</p>
    </div>
  <//>`;
}

/** Criar ou editar um grupo: nome, onde fica e quais linhas entram. */
export const openGroupSheet = (props) => openSheet((close) => html`<${GroupSheet} ...${props} close=${close} />`);

function GroupSheet({ data, group, keys, flow: rowFlow, close }) {
  const editing = !!group;
  const rows = allRows(data);
  const [name, setName] = useState(group?.name || "");
  const [where, setWhere] = useState(group ? group.section || `own:${group.flow}` : `own:${rowFlow || "saida"}`);
  const [picked, setPicked] = useState(() => new Set(keys || (group ? rows.filter((r) => r.group_id === group.id).map((r) => r.key) : [])));
  const flow = flowOfPlace(where);
  const locked = editing ? group.flow : keys?.length ? rowFlow : null; // grupo de saídas não recebe entradas
  const options = [["own:saida", "Seção própria, nas saídas"], ["own:entrada", "Seção própria, nas entradas"],
    ...Object.entries(SECTION_TITLES).map(([k, t]) => [k, `Dentro de ${t}`])].filter(([v]) => !locked || flowOfPlace(v) === locked);
  const candidates = rows.filter((r) => flowOf(r) === flow);
  const toggle = (key, on) => setPicked((p) => {
    const next = new Set(p);
    if (on) next.add(key); else next.delete(key);
    return next;
  });

  const save = async () => {
    if (!name.trim()) {
      toast("Dê um nome ao grupo");
      return;
    }
    const chosen = candidates.filter((r) => picked.has(r.key)).map((r) => r.key);
    const body = { name, section: where.startsWith("own:") ? null : where, flow, keys: chosen };
    const g = editing ? await api.put(`/api/planning/grid/groups/${group.id}`, body) : await api.post("/api/planning/grid/groups", body);
    toast(editing ? `Grupo “${g.name}” salvo` : `Grupo “${g.name}” criado${chosen.length ? ` com ${f.plural(chosen.length, "linha", "linhas")}` : ""}`);
    changed();
    close(true);
  };
  const remove = async () => {
    if (!(await confirm({ title: `Excluir o grupo “${group.name}”?`, danger: true, ok: "Excluir grupo",
      message: "Nenhum lançamento é apagado: as linhas do grupo voltam para o lugar automático." }))) return;
    await api.del(`/api/planning/grid/groups/${group.id}`);
    toast(`Grupo “${group.name}” excluído`);
    changed();
    close(true);
  };

  return html`<${Sheet} title=${editing ? "Editar grupo" : "Novo grupo"} close=${close} foot=${html`
      ${editing ? html`<${AsyncButton} cls="btn" style="color:var(--neg)" onClick=${remove}>Excluir grupo<//>` : null}
      <${AsyncButton} cls="btn primary" onClick=${save}>${editing ? "Salvar" : "Criar grupo"}<//>`}>
    <div class="form">
      <${Field} label="Nome"><input value=${name} maxlength="60" placeholder="Ex.: Cartão C6" autofocus
        onInput=${(e) => setName(e.target.value)} onKeyDown=${(e) => e.key === "Enter" && e.preventDefault()} /><//>
      <${Field} label="Onde fica" hint=${where.startsWith("own:") ? "Aparece como uma seção da tabela, com o total dela." : "Aparece dentro da seção, com subtotal."}>
        <select value=${where} onChange=${(e) => setWhere(e.target.value)}>${options.map(([v, t]) => html`<option value=${v}>${t}</option>`)}</select><//>
      <div class="field"><span>Linhas neste grupo</span>
        ${candidates.length ? html`<div class="pick-list">${candidates.map((r) => html`<label class="check" key=${r.key}>
            <input type="checkbox" class="cb" checked=${picked.has(r.key)} onChange=${(e) => toggle(r.key, e.target.checked)} />
            <span class="grow" style="min-width:0"><b class="ellipsis">${r.label}</b><small class="ellipsis">${placeName(data, r.sectionKey, r.group_id)}</small></span></label>`)}</div>`
          : html`<p class="small muted">Nenhuma linha de ${flow === "entrada" ? "entradas" : "saídas"} na tabela ainda.</p>`}
      </div>
    </div>
  <//>`;
}
