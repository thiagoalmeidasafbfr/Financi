// Lista de lançamentos (agrupada por dia), usada em Lançamentos, nas contas, nas faturas e no Início.
import { html } from "../vendor/preact-htm.js";
import { api } from "../lib/api.js";
import * as f from "../lib/format.js";
import { changed, toast } from "../lib/store.js";
import { editTransaction } from "../pages/entry.js";
import { Amount, Badge, Icon, StatusBadge, chooseScope } from "./components.js";

const initials = (s) => (s || "?").trim().slice(0, 1).toUpperCase();

export async function quickPay(t) {
  await api.post(`/api/transactions/${t.id}/pay`, {});
  toast(t.kind === "receita" ? "Recebido" : "Pago", {
    label: "Desfazer",
    run: async () => { await api.put(`/api/transactions/${t.id}`, { paid: false }); changed(); },
  });
  changed();
}

/** Exclui um lançamento (em recorrência/parcelamento pergunta o alcance). Resolve com o número de removidos. */
export async function deleteTx(t) {
  let scope = "one";
  if (t.series_id) {
    scope = await chooseScope({ action: "excluir", seriesKind: t.series_kind });
    if (!scope) return 0;
  }
  const r = await api.del(`/api/transactions/${t.id}${scope === "one" ? "" : `?scope=${scope}`}`);
  toast(r.removed > 1 ? f.plural(r.removed, "lançamento excluído", "lançamentos excluídos") : "Lançamento excluído");
  changed();
  return r.removed;
}

export function TxRow({ t, showAccount = true, selecting, selected, onToggle, showDate, onDelete }) {
  const transfer = t.kind === "transferencia";
  const cat = transfer ? (Number(t.amount) < 0 ? `para ${t.other_account || "outra conta"}` : `de ${t.other_account || "outra conta"}`)
    : t.category ? (t.parent ? `${t.parent} › ${t.category}` : t.category) : "Sem categoria";
  const parts = transfer && showAccount
    ? [Number(t.amount) < 0 ? `${t.account} → ${t.other_account || "outra conta"}` : `${t.other_account || "outra conta"} → ${t.account}`]
    : [cat];
  if (showAccount && !transfer) parts.push(t.account);
  if (showDate) parts.push(f.dm(t.date));
  const due = t.status !== "pago" && t.due_date && t.due_date !== t.date ? `vence ${f.dm(t.due_date)}` : null;
  const open = () => (selecting ? onToggle(t.id) : editTransaction(t.id));
  const pending = t.status !== "pago";
  return html`<div class="item" role="button" tabindex="0" onClick=${open} onKeyDown=${(e) => e.key === "Enter" && open()} style="cursor:pointer">
    ${selecting ? html`<input type="checkbox" class="cb" checked=${selected} onClick=${(e) => e.stopPropagation()} onChange=${() => onToggle(t.id)} aria-label="Selecionar" />` : null}
    <span class=${`dot ${transfer ? "" : t.kind === "receita" ? "pos" : t.category ? "" : "neg"}`}>
      ${transfer ? html`<${Icon} name="transfer" />` : t.kind === "receita" ? html`<${Icon} name="in" />` : initials(t.parent || t.category || "?")}</span>
    <span class="main">
      <span class="title">${t.description}</span>
      <span class="desc">${parts.filter(Boolean).join(" · ")}</span>
      ${t.installment_n || t.series_kind === "recorrente" || (!t.reviewed && t.import_id && !transfer) ? html`<span class="row" style="gap:4px;margin-top:2px">
        ${t.installment_n ? html`<${Badge}>${t.installment_n}/${t.installment_total}<//>` : t.series_kind === "recorrente" ? html`<${Badge}><${Icon} name="repeat" size="11" /> mensal<//>` : null}
        ${!t.reviewed && t.import_id && !transfer ? html`<${Badge} tone="accent">revisar<//>` : null}</span>` : null}
    </span>
    <span class="end"><${Amount} value=${t.amount} kind=${t.kind} />
      ${pending ? html`<span class="row nowrap" style="gap:4px"><${StatusBadge} status=${t.status} />${due ? html`<span class="xs muted">${due}</span>` : null}</span>` : null}</span>
    ${pending && !selecting && !(t.invoice_id && !transfer) ? html`<button class="icon-btn" title=${t.kind === "receita" ? "Marcar recebido" : "Marcar pago"}
      aria-label=${t.kind === "receita" ? "Marcar recebido" : "Marcar pago"} onClick=${(e) => { e.stopPropagation(); quickPay(t); }}><${Icon} name="check" /></button>` : null}
    ${onDelete && !selecting ? html`<button class="icon-btn plain row-del" title="Excluir" aria-label=${`Excluir ${t.description}`}
      onClick=${(e) => { e.stopPropagation(); onDelete(t); }}><${Icon} name="trash" /></button>` : null}
  </div>`;
}

/** Agrupa por data (do mais novo para o mais antigo, como veio da API). */
export function TxGroups({ items, showAccount = true, selecting, selected, onToggle, onDelete }) {
  // na lista geral a transferência aparece uma vez (o lado que sai), quando os dois lados estão na lista
  const outgoing = new Set(items.filter((t) => t.transfer_id && Number(t.amount) < 0).map((t) => t.transfer_id));
  const shown = showAccount ? items.filter((t) => !(t.transfer_id && Number(t.amount) > 0 && outgoing.has(t.transfer_id))) : items;
  const groups = [];
  for (const t of shown) {
    const last = groups.at(-1);
    if (last && last.date === t.date) last.items.push(t);
    else groups.push({ date: t.date, items: [t] });
  }
  return html`<div class="list">${groups.map((g) => html`<div key=${g.date}>
    <div class="day"><span>${f.dayLabel(g.date)}</span></div>
    ${g.items.map((t) => html`<${TxRow} key=${t.id} t=${t} showAccount=${showAccount} selecting=${selecting} selected=${selected?.has(t.id)} onToggle=${onToggle} onDelete=${onDelete} />`)}
  </div>`)}</div>`;
}
