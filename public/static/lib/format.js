// Formatação em português (Brasil): dinheiro, datas e meses. Datas da API chegam como "AAAA-MM-DD".
const BRL = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const NUM = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const PCT = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 0 });
const MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
const WEEK = ["dom.", "seg.", "ter.", "qua.", "qui.", "sex.", "sáb."];

export const money = (v) => BRL.format(Number(v) || 0).replace(/\u00a0/g, " ");
export const number = (v) => NUM.format(Number(v) || 0);
export const pct = (v) => (v === null || v === undefined || !isFinite(v) ? "—" : PCT.format(v));
/** Valor com sinal (entrada +, saída −), para extratos. */
export const signed = (v) => (Number(v) > 0 ? "+" : Number(v) < 0 ? "−" : "") + money(Math.abs(Number(v) || 0));
/** Variação em %, com sinal (comparações). */
export const delta = (now, before) => {
  if (!before) return null;
  return (Number(now) - Number(before)) / Math.abs(Number(before));
};

/** "1.234,56", "1234,56", "1234.56" ou "1.700" → número (null se vazio ou inválido). */
export function parseMoney(text) {
  if (text === null || text === undefined) return null;
  let s = String(text).trim().replace(/[R$\s]/g, "");
  if (!s) return null;
  if (s.includes(",")) s = s.replace(/\./g, "").replace(",", ".");
  else if (/^-?\d{1,3}(\.\d{3})+$/.test(s)) s = s.replace(/\./g, ""); // "1.700" é mil e setecentos, não 1,7
  const n = Number(s);
  return isFinite(n) ? Math.round(n * 100) / 100 : null;
}
/** Número para preencher um campo de valor ("1234,5" → "1234,50"). */
export const moneyInput = (v) => (v === null || v === undefined || v === "" ? "" : NUM.format(Math.abs(Number(v))).replace(/\./g, ""));

// ------------------------------------------------------------ datas (sem fuso: tudo é data local)
export const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const parse = (s) => { const [y, m, d] = s.slice(0, 10).split("-").map(Number); return new Date(y, m - 1, d || 1); };
export const today = () => iso(new Date());
export const monthStart = (s) => `${s.slice(0, 7)}-01`;
export const monthEnd = (s) => { const d = parse(monthStart(s)); return iso(new Date(d.getFullYear(), d.getMonth() + 1, 0)); };
export const addMonths = (s, n) => { const d = parse(monthStart(s)); return iso(new Date(d.getFullYear(), d.getMonth() + n, 1)); };
export const addDays = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return iso(d); };

export const dm = (s) => (s ? `${s.slice(8, 10)}/${s.slice(5, 7)}` : "");
export const dmy = (s) => (s ? `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}` : "");
export const monthName = (s) => MONTHS[Number(s.slice(5, 7)) - 1];
export const monthLabel = (s) => `${monthName(s)} de ${s.slice(0, 4)}`;
export const monthShort = (s) => `${monthName(s).slice(0, 3)}/${s.slice(2, 4)}`;
export const monthAbbr = (s) => monthName(s).slice(0, 3);
export function dayLabel(s) {
  const t = today();
  if (s === t) return "Hoje";
  if (s === addDays(t, -1)) return "Ontem";
  if (s === addDays(t, 1)) return "Amanhã";
  const d = parse(s);
  const base = `${WEEK[d.getDay()]} ${d.getDate()} de ${MONTHS[d.getMonth()].slice(0, 3)}`;
  return s.slice(0, 4) === t.slice(0, 4) ? base : `${base} de ${s.slice(0, 4)}`;
}
const WEEKDAY = ["domingo", "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado"];
/** "quinta-feira, 17 de dezembro" (linha de data do topo). */
export const longDate = (s) => { const d = parse(s); return `${WEEKDAY[d.getDay()]}, ${d.getDate()} de ${MONTHS[d.getMonth()]}`; };
/** "em 3 dias", "hoje", "há 2 dias" (vencimentos). */
export function relative(s) {
  const days = Math.round((parse(s) - parse(today())) / 86400000);
  if (days === 0) return "hoje";
  if (days === 1) return "amanhã";
  if (days === -1) return "ontem";
  return days > 0 ? `em ${days} dias` : `há ${-days} dias`;
}

export const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
export const KIND_LABEL = { corrente: "Conta corrente", poupanca: "Poupança", dinheiro: "Dinheiro", investimento: "Investimento", cartao: "Cartão de crédito" };
export const LOAN_KIND = { emprestimo: "Empréstimo", consignado: "Consignado", financiamento: "Financiamento", cheque_especial: "Cheque especial", acordo: "Acordo", outro: "Outro" };
export const FREQ = { mensal: "todo mês", semanal: "toda semana", anual: "todo ano" };
export const INVOICE_STATUS = { aberta: ["Aberta", "accent"], fechada: ["Fechada", "warn"], vencida: ["Vencida", "neg"], paga: ["Paga", "pos"] };
