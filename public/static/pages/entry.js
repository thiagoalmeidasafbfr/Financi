// O formulário único do "+": despesa, receita ou transferência; repetir ou parcelar; editar e excluir
// (em recorrências e parcelamentos pergunta se vale só para este, este e os próximos, ou todos).
// Um lançamento novo também pode começar falando ("gastei 45 no mercado") ou pela foto do recibo (com IA).
import { html, useEffect, useMemo, useRef, useState } from "../vendor/preact-htm.js";
import { api, qs } from "../lib/api.js";
import * as f from "../lib/format.js";
import { parseSpoken } from "../lib/spoken.js";
import { changed, getState, openSheet, toast } from "../lib/store.js";
import {
  AccountSelect, AsyncButton, Badge, CategorySelect, Field, Icon, MoneyInput, Seg, Sheet, StatusBadge, Switch,
  categoryLabel, chooseScope, confirm,
} from "../ui/components.js";
import { canListen, listen } from "../ui/voice.js";

const KINDS = [["despesa", "Despesa"], ["receita", "Receita"], ["transferencia", "Transferência"]];

/** Abre o formulário. tx: lançamento para editar; defaults: valores iniciais de um novo. Resolve true se gravou. */
export const openEntry = ({ tx = null, defaults = {} } = {}) =>
  openSheet((close) => html`<${EntryForm} tx=${tx} defaults=${defaults} close=${close} />`);

/** Abre um lançamento pelo id (busca o atual no servidor). */
export async function editTransaction(id) {
  const tx = await api.get(`/api/transactions/${id}`);
  return openEntry({ tx });
}

/** Foto → JPEG de até 1600 px (recibos de celular chegam com vários MB; o servidor aceita até 4 MB). */
async function shrinkImage(file, max = 1600) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = () => reject(new Error("Não foi possível abrir esta imagem"));
      i.src = url;
    });
    const scale = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
  } finally {
    URL.revokeObjectURL(url);
  }
}

function initial(tx, defaults) {
  if (!tx) {
    const date = defaults.date || f.today();
    return {
      kind: defaults.kind || "despesa", amount: defaults.amount ?? null, description: defaults.description || "",
      account_id: defaults.account_id ?? null, to_account_id: defaults.to_account_id ?? null, category_id: defaults.category_id ?? null,
      date, due_date: "", paid: date <= f.today(), notes: "", invoice_id: null,
      mode: "uma", frequency: "mensal", repeatEnd: "sempre", count: 12, until: "", installments: 2,
    };
  }
  const isTransfer = tx.kind === "transferencia";
  const outgoing = Number(tx.amount) < 0;
  return {
    kind: tx.kind, amount: Math.abs(Number(tx.amount)), description: tx.description || "",
    account_id: isTransfer && !outgoing ? tx.other_account_id : tx.account_id,
    to_account_id: isTransfer ? (outgoing ? tx.other_account_id : tx.account_id) : null,
    category_id: tx.category_id, date: tx.date, due_date: tx.due_date || "", paid: tx.status === "pago", notes: tx.notes || "",
    invoice_id: tx.invoice_id, mode: "uma",
  };
}

function EntryForm({ tx, defaults, close }) {
  const editing = !!tx;
  const start = useMemo(() => initial(tx, defaults), []);
  const [v, setV] = useState(start);
  const [manualCategory, setManualCategory] = useState(editing || !!defaults.category_id);
  const [quick, setQuick] = useState(null);
  const [invoices, setInvoices] = useState(null);
  const { accounts } = getState();
  const put = (patch) => setV((s) => ({ ...s, ...patch }));
  const account = accounts.find((a) => a.id === v.account_id);
  const isCard = account?.kind === "cartao";
  const transfer = v.kind === "transferencia";
  const toCard = transfer && accounts.find((a) => a.id === v.to_account_id)?.kind === "cartao";
  const estorno = editing && tx.kind === "despesa" && Number(tx.amount) > 0;
  const { status } = getState();
  const [capture, setCapture] = useState(null); // voz ou foto: { mode, text, listening, busy, done, error }
  const mic = useRef(null);
  const fileRef = useRef(null);
  useEffect(() => () => mic.current?.stop(), []);

  // conta e categorias mais usadas (para um lançamento novo)
  useEffect(() => {
    if (editing) return;
    api.get("/api/transactions/quick", { quiet: true }).then((q) => {
      setQuick(q);
      setV((s) => (s.account_id ? s : { ...s, account_id: q.account_id }));
    }).catch(() => null);
  }, []);

  // categoria sugerida pela descrição (lançamentos parecidos, recorrências e regras)
  const guessTimer = useRef(null);
  useEffect(() => {
    if (manualCategory || transfer || v.description.trim().length < 3) return undefined;
    clearTimeout(guessTimer.current);
    guessTimer.current = setTimeout(() => {
      api.get(`/api/transactions/guess${qs({ description: v.description, kind: v.kind })}`, { quiet: true })
        .then((g) => g.category_id && setV((s) => ({ ...s, category_id: g.category_id }))).catch(() => null);
    }, 350);
    return () => clearTimeout(guessTimer.current);
  }, [v.description, v.kind, manualCategory]);

  // faturas do cartão (para escolher em qual a compra entra)
  const invoiceCard = isCard ? v.account_id : toCard ? v.to_account_id : null;
  useEffect(() => {
    setInvoices(null);
    if (invoiceCard) api.get(`/api/cards/${invoiceCard}/invoices`, { quiet: true }).then(setInvoices).catch(() => null);
  }, [invoiceCard]);

  const setKind = (kind) => {
    if (kind === v.kind) return;
    const patch = { kind, category_id: null };
    if (v.kind === "transferencia") patch.to_account_id = null;
    if (kind === "transferencia" && isCard) patch.account_id = null;
    setManualCategory(false);
    put(patch);
  };
  const setDate = (date) => put({ date, ...(editing ? {} : { paid: date <= f.today() }) });

  // campos vindos da voz ou do recibo: a pessoa confere e salva
  function fill(got) {
    setManualCategory(!!got.category_id);
    setV((s) => {
      const patch = {};
      if (got.kind && got.kind !== s.kind) {
        patch.kind = got.kind;
        patch.category_id = null;
        if (s.kind === "transferencia") patch.to_account_id = null;
        if (got.kind === "transferencia" && accounts.find((a) => a.id === s.account_id)?.kind === "cartao") patch.account_id = null;
      }
      if (got.amount) patch.amount = got.amount;
      if (got.description) patch.description = got.description;
      if (got.date) { patch.date = got.date; patch.paid = got.date <= f.today(); }
      if (got.installments) { patch.mode = "parcelar"; patch.installments = got.installments; }
      if (got.category_id) patch.category_id = got.category_id;
      return { ...s, ...patch };
    });
  }
  async function speak() {
    if (mic.current) { mic.current.stop(); return; }
    setCapture({ mode: "voz", listening: true, text: "" });
    try {
      mic.current = listen({ onText: (text) => setCapture({ mode: "voz", listening: true, text }) });
      const said = await mic.current.done;
      mic.current = null;
      if (!said) { setCapture({ mode: "voz", error: "Não ouvi nada. Toque em Falar e tente de novo." }); return; }
      fill(parseSpoken(said));
      setCapture({ mode: "voz", done: true, text: said });
    } catch (e) {
      mic.current = null;
      setCapture({ mode: "voz", error: e.message });
    }
  }
  async function readPhoto(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setCapture({ mode: "foto", busy: true });
    try {
      const form = new FormData();
      form.append("file", await shrinkImage(file), "recibo.jpg");
      const got = await api.post("/api/receipt", form, { quiet: true });
      fill(got);
      setCapture({ mode: "foto", done: true });
    } catch (err) {
      setCapture({ mode: "foto", error: err.message || "Não foi possível ler a foto" });
    }
  }
  const canPhoto = !!status?.ai;

  const per = v.mode === "parcelar" && v.amount && v.installments >= 2 ? v.amount / v.installments : null;
  const invoiceOptions = (invoices || []).filter((i) => i.status !== "paga" || i.id === v.invoice_id).slice().reverse()
    .filter((i) => i.month >= f.addMonths(v.date, -2) && i.month <= f.addMonths(v.date, 3));

  function body() {
    const b = { kind: v.kind, account_id: v.account_id, amount: v.amount, description: v.description.trim() || null, date: v.date };
    if (transfer) b.to_account_id = v.to_account_id;
    else b.category_id = v.category_id;
    if (!isCard) b.paid = v.paid;
    if (!isCard && !transfer && v.due_date && v.due_date !== v.date) b.due_date = v.due_date;
    if (v.notes.trim()) b.notes = v.notes.trim();
    if (v.invoice_id && (isCard || toCard)) b.invoice_id = v.invoice_id;
    return b;
  }
  function validate() {
    if (!v.amount || v.amount <= 0) return "Informe o valor";
    if (!v.account_id) return transfer ? "Escolha a conta de origem" : "Escolha a conta ou o cartão";
    if (transfer && !v.to_account_id) return "Escolha a conta de destino";
    if (!transfer && !v.description.trim()) return "Informe a descrição";
    if (v.mode === "parcelar" && (!v.installments || v.installments < 2)) return "Parcelamento: 2 parcelas ou mais";
    if (v.mode === "repetir" && v.repeatEnd === "ate" && !v.until) return "Informe até quando repete";
    return null;
  }

  async function save() {
    const err = validate();
    if (err) return toast(err);
    if (!editing) {
      const b = body();
      if (v.mode === "parcelar") b.installments = Number(v.installments);
      if (v.mode === "repetir") {
        b.repeat = { frequency: v.frequency };
        if (v.repeatEnd === "vezes") b.repeat.count = Number(v.count);
        if (v.repeatEnd === "ate") b.repeat.until = v.until;
      }
      const r = await api.post("/api/transactions", b);
      toast(v.mode === "parcelar" ? `${r.created} parcelas lançadas` : v.mode === "repetir" ? "Recorrência criada" : "Lançamento salvo");
      changed();
      return close(true);
    }
    // edição: só o que mudou
    const now = body();
    const before = initial(tx, {});
    const diff = {};
    for (const [k, val] of Object.entries(now)) {
      const old = k === "description" ? before.description.trim() || null : k === "notes" ? (before.notes || "").trim() || null : before[k];
      if (k === "due_date" ? (val || null) !== (before.due_date || null) : val !== old) diff[k] = val;
    }
    if (!isCard && !transfer && !now.due_date && before.due_date && before.due_date !== v.date) diff.due_date = null;
    if (tx.notes && !v.notes.trim()) diff.notes = null;
    if (!Object.keys(diff).length) return close(false);
    let scope = "one";
    const onlyStatus = Object.keys(diff).every((k) => k === "paid");
    if (tx.series_id && !onlyStatus) {
      scope = await chooseScope({ action: "alterar", seriesKind: tx.series_kind });
      if (!scope) return undefined;
    }
    await api.put(`/api/transactions/${tx.id}${qs({ scope: scope === "one" ? null : scope })}`, diff);
    toast("Alteração salva");
    changed();
    return close(true);
  }

  async function remove() {
    let scope = "one";
    if (tx.series_id) {
      scope = await chooseScope({ action: "excluir", seriesKind: tx.series_kind });
      if (!scope) return;
    } else if (!(await confirm({ title: "Excluir lançamento", message: transfer ? "A transferência sai das duas contas." : `“${tx.description}” será excluído.`, ok: "Excluir", danger: true }))) return;
    const r = await api.del(`/api/transactions/${tx.id}${qs({ scope: scope === "one" ? null : scope })}`);
    toast(r.removed > 1 ? `${r.removed} lançamentos excluídos` : "Lançamento excluído");
    changed();
    close(true);
  }

  async function togglePaid() {
    if (tx.status === "pago") await api.put(`/api/transactions/${tx.id}`, { paid: false });
    else await api.post(`/api/transactions/${tx.id}/pay`, {});
    toast(tx.status === "pago" ? "Voltou para pendente" : tx.kind === "receita" ? "Marcado como recebido" : "Marcado como pago");
    changed();
    close(true);
  }

  const title = editing ? (transfer ? "Transferência" : tx.kind === "receita" ? "Receita" : "Despesa") : "Novo lançamento";
  const frequent = quick?.frequent?.[v.kind] || [];
  const seriesInfo = editing && tx.series_id ? (tx.installment_n ? `Parcela ${tx.installment_n} de ${tx.installment_total}` : "Recorrência") : null;

  return html`<${Sheet} title=${title} close=${close} foot=${html`
    ${editing ? html`<button class="btn danger" onClick=${remove}><${Icon} name="trash" />Excluir</button>` : null}
    ${editing && !(isCard && !transfer) ? html`<${AsyncButton} onClick=${togglePaid}>${tx.status === "pago" ? "Marcar pendente" : tx.kind === "receita" ? "Recebido" : "Pago"}<//>` : null}
    <${AsyncButton} cls="btn primary" onClick=${save}>Salvar<//>`}>
    <div class="form">
      ${editing ? html`<div class="row">${seriesInfo ? html`<${Badge} tone="accent">${seriesInfo}<//>` : null}
        <${StatusBadge} status=${tx.status} />${tx.import_id ? html`<${Badge}>do extrato<//>` : null}${estorno ? html`<${Badge} tone="pos">estorno<//>` : null}
        ${tx.invoice_month ? html`<${Badge}>fatura ${f.monthShort(tx.invoice_month)}<//>` : null}</div>` : null}
      ${!editing && (canListen() || canPhoto) ? html`<div class="capture">
          ${canListen() ? html`<button type="button" class=${`capture-btn ${capture?.listening ? "on" : ""}`} onClick=${speak}>
            <${Icon} name="mic" />${capture?.listening ? "Ouvindo… toque para parar" : "Falar"}</button>` : null}
          ${canPhoto ? html`<button type="button" class="capture-btn" disabled=${!!capture?.busy} onClick=${() => fileRef.current?.click()}>
            <${Icon} name="camera" />Foto do recibo</button>
            <input ref=${fileRef} type="file" accept="image/*" hidden onChange=${readPhoto} />` : null}
        </div>
        ${capture ? html`<div class=${`capture-note ${capture.error ? "neg" : ""}`} role="status">
          ${capture.busy ? html`<span class="spinner sm"></span><span>Lendo o recibo…</span>`
            : capture.error ? html`<${Icon} name="alert" /><span>${capture.error}</span>`
            : capture.listening ? html`<${Icon} name="mic" /><span>${capture.text ? `“${capture.text}”` : "Diga algo como “gastei 45 reais no mercado” ou “recebi 3 mil de salário”."}</span>`
            : capture.mode === "voz" ? html`<${Icon} name="check" /><span>Ouvi “${capture.text}”. Confira os campos e salve.</span>`
            : html`<${Icon} name="check" /><span>Campos preenchidos pela foto. Confira antes de salvar.</span>`}
        </div>` : null}` : null}
      <${Seg} full value=${v.kind} options=${KINDS} onChange=${setKind} />
      <${Field} label=${v.mode === "parcelar" ? "Valor total" : "Valor"}>
        <${MoneyInput} big autofocus=${!editing} value=${v.amount} onInput=${(amount) => put({ amount })} aria-label="Valor" />
      <//>
      ${per ? html`<p class="small muted" style="margin-top:-8px">${v.installments}× de ${f.money(per)}</p>` : null}
      ${transfer ? html`<div class="two form">
          <${Field} label="De"><${AccountSelect} which="noncard" value=${v.account_id} onChange=${(account_id) => put({ account_id })} empty="Escolha" /><//>
          <${Field} label="Para"><${AccountSelect} value=${v.to_account_id} exclude=${v.account_id} onChange=${(to_account_id) => put({ to_account_id, invoice_id: null })} empty="Escolha" /><//>
        </div>
        ${toCard ? html`<p class="small muted" style="margin-top:-8px">Pagamento de fatura do cartão.</p>` : null}
        <${Field} label="Descrição (opcional)"><input value=${v.description} maxlength="255" onInput=${(e) => put({ description: e.target.value })} /><//>`
      : html`<${Field} label="Descrição"><input value=${v.description} maxlength="255" placeholder=${v.kind === "receita" ? "Ex.: Salário" : "Ex.: Mercado"}
            onInput=${(e) => put({ description: e.target.value })} /><//>
        <${Field} label="Categoria"><${CategorySelect} kind=${v.kind} value=${v.category_id} onChange=${(category_id) => { setManualCategory(true); put({ category_id }); }} /><//>
        ${frequent.length && !editing ? html`<div class="chips" style="margin-top:-8px">${frequent.slice(0, 6).map((id) => html`<button type="button"
            class=${`chip ${v.category_id === id ? "on" : ""}`} onClick=${() => { setManualCategory(true); put({ category_id: id }); }}>${categoryLabel(id).split(" › ").pop()}</button>`)}</div>` : null}
        <${Field} label=${v.kind === "receita" ? "Conta" : "Conta ou cartão"}>
          <${AccountSelect} value=${v.account_id} onChange=${(account_id) => put({ account_id, invoice_id: null })} empty="Escolha" /><//>`}
      <div class="two form">
        <${Field} label=${isCard ? "Data da compra" : "Data"}><input type="date" value=${v.date} required onInput=${(e) => e.target.value && setDate(e.target.value)} /><//>
        ${isCard && !transfer ? html`<div class="field"><span>Fatura</span>
            ${invoiceOptions.length ? html`<select value=${v.invoice_id ?? ""} onChange=${(e) => put({ invoice_id: e.target.value ? Number(e.target.value) : null })}>
              <option value="">Automática (pelo fechamento)</option>
              ${invoiceOptions.map((i) => html`<option value=${i.id}>${f.monthShort(i.month)} · vence ${f.dm(i.due_date)}</option>`)}</select>`
              : html`<small class="hint" style="padding-top:12px">Entra na fatura pelo dia de fechamento.</small>`}</div>`
          : html`<div class="field"><span>Situação</span><${Switch} checked=${v.paid} onChange=${(paid) => put({ paid })}
              label=${v.paid ? (v.kind === "receita" ? "Recebido" : "Pago") : "Pendente"} /></div>`}
      </div>
      ${!editing && !transfer ? html`<div class="stack-sm">
          <${Seg} value=${v.mode} options=${[["uma", "Uma vez"], ["repetir", "Repetir"], ["parcelar", "Parcelar"]]} onChange=${(mode) => put({ mode })} />
          ${v.mode === "repetir" ? html`<div class="two form" style="margin-top:8px">
              <${Field} label="Frequência"><select value=${v.frequency} onChange=${(e) => put({ frequency: e.target.value })}>
                <option value="mensal">Todo mês</option><option value="semanal">Toda semana</option><option value="anual">Todo ano</option></select><//>
              <${Field} label="Até"><select value=${v.repeatEnd} onChange=${(e) => put({ repeatEnd: e.target.value })}>
                <option value="sempre">Sem data para acabar</option><option value="vezes">Número de vezes</option><option value="ate">Uma data</option></select><//>
              ${v.repeatEnd === "vezes" ? html`<${Field} label="Quantas vezes"><input type="number" min="1" max="480" inputmode="numeric" value=${v.count} onInput=${(e) => put({ count: e.target.value })} /><//>` : null}
              ${v.repeatEnd === "ate" ? html`<${Field} label="Última data"><input type="date" value=${v.until} min=${v.date} onInput=${(e) => put({ until: e.target.value })} /><//>` : null}
            </div>
            <p class="small muted">${v.repeatEnd === "sempre" ? "Os próximos 12 meses ficam lançados como pendentes; o app estende sozinho." : "Cada ocorrência vira um lançamento pendente."}</p>` : null}
          ${v.mode === "parcelar" ? html`<div class="two form" style="margin-top:8px">
              <${Field} label="Parcelas"><input type="number" min="2" max="480" inputmode="numeric" value=${v.installments} onInput=${(e) => put({ installments: Number(e.target.value) })} /><//>
              <div class="field"><span>Cada parcela</span><b class="money" style="padding-top:12px">${per ? f.money(per) : "—"}</b></div></div>
            <p class="small muted">${isCard ? "Cada parcela entra numa fatura, a partir desta." : "Uma parcela por mês, a partir da data."} Centavos de diferença vão na última.</p>` : null}
        </div>` : null}
      <details class="more" open=${!!(v.notes || (v.due_date && v.due_date !== v.date))}>
        <summary>Mais opções</summary>
        <div class="form">
          ${!isCard && !transfer ? html`<${Field} label="Vencimento" hint="Se for pago em outra data que não a do lançamento (competência)">
              <input type="date" value=${v.due_date} onInput=${(e) => put({ due_date: e.target.value })} /><//>` : null}
          ${toCard && invoiceOptions.length ? html`<${Field} label="Fatura paga"><select value=${v.invoice_id ?? ""} onChange=${(e) => put({ invoice_id: e.target.value ? Number(e.target.value) : null })}>
              <option value="">A mais antiga em aberto</option>${invoiceOptions.map((i) => html`<option value=${i.id}>${f.monthShort(i.month)} · ${f.money(i.remaining)}</option>`)}</select><//>` : null}
          <${Field} label="Observação"><textarea maxlength="2000" value=${v.notes} onInput=${(e) => put({ notes: e.target.value })}></textarea><//>
          ${editing && tx.categorized_by && tx.categorized_by !== "manual" ? html`<p class="small muted">Categoria sugerida ${tx.categorized_by === "ia" ? "pela IA" : "por regra"}.</p>` : null}
        </div>
      </details>
    </div>
  <//>`;
}
