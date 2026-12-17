// Lançar falando: transforma uma frase como "gastei 45 reais no mercado ontem" em campos do formulário.
// Tudo roda no aparelho, sem IA: valor, tipo (recebi/ganhei → receita), data (hoje, ontem, dia 5), parcelas
// ("em 3 vezes") e o resto vira a descrição. A categoria vem da sugestão normal do formulário pela descrição.
import * as f from "./format.js";

const WORDS = {
  um: 1, uma: 1, dois: 2, duas: 2, "três": 3, tres: 3, quatro: 4, cinco: 5, seis: 6, sete: 7, oito: 8, nove: 9, dez: 10,
  onze: 11, doze: 12, treze: 13, catorze: 14, quatorze: 14, quinze: 15, dezesseis: 16, dezessete: 17, dezoito: 18,
  dezenove: 19, vinte: 20, trinta: 30, quarenta: 40, cinquenta: 50, sessenta: 60, setenta: 70, oitenta: 80, noventa: 90,
  cem: 100, cento: 100, duzentos: 200, duzentas: 200, trezentos: 300, trezentas: 300, quatrocentos: 400, quatrocentas: 400,
  quinhentos: 500, quinhentas: 500, seiscentos: 600, seiscentas: 600, setecentos: 700, setecentas: 700, oitocentos: 800,
  oitocentas: 800, novecentos: 900, novecentas: 900,
};
const isNumWord = (w) => w in WORDS || w === "mil";

/** "cento e vinte e cinco reais" → "125 reais"; "mil e quinhentos" → "1500". "um"/"uma" sozinhos são artigo. */
function wordsToDigits(text) {
  const toks = text.split(/\s+/);
  const out = [];
  for (let i = 0; i < toks.length; i++) {
    if (!isNumWord(toks[i])) { out.push(toks[i]); continue; }
    let total = 0;
    let cur = 0;
    let j = i;
    let used = 0;
    let last = Infinity; // cada parte seguinte é menor: cento (e) vinte (e) cinco; "doze e cinquenta" são dois números
    const fits = (w) => (w === "mil" ? !total : w in WORDS && WORDS[w] < last);
    while (j < toks.length) {
      const w = toks[j];
      if (w === "mil" && fits(w)) { total += (cur || 1) * 1000; cur = 0; last = 1000; used++; j++; continue; }
      if (w in WORDS && fits(w)) { cur += WORDS[w]; last = WORDS[w] >= 100 ? 100 : WORDS[w] >= 20 ? 10 : 1; used++; j++; continue; }
      if (w === "e" && used && j + 1 < toks.length && fits(toks[j + 1])) { j++; continue; }
      break;
    }
    const single = used === 1 && (toks[i] === "um" || toks[i] === "uma");
    if (single && !/^(real|reais|mil)$/.test(toks[i + 1] || "")) { out.push(toks[i]); continue; }
    out.push(String(total + cur));
    i = j - 1;
  }
  return out.join(" ");
}

const num = (int, dec) => Number(int.replace(/\./g, "")) + (dec ? Number(dec.padEnd(2, "0")) / 100 : 0);

const AMOUNT = [
  // 45 reais e 90 centavos · 45 reais e 90 · 45 e 90 centavos
  /(?:r\$\s*)?(\d+)\s*(?:reais|real)\s+e\s+(\d{1,2})(?:\s*centavos?)?\b/,
  /(?:r\$\s*)?(\d+)\s+e\s+(\d{1,2})\s*centavos?\b/,
  /(?:r\$\s*)?(\d+)\s+e\s+(\d{2})\b/, // "doze e cinquenta" → 12,50
  // R$ 1.234,56 · 1234,56 · 23.90 · 45 reais · R$ 45
  /r\$\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:[,.](\d{1,2}))?\b/,
  /(\d{1,3}(?:\.\d{3})+|\d+)(?:[,.](\d{1,2}))?\s*(?:reais|real|conto|contos|pila)\b/,
  /(\d{1,3}(?:\.\d{3})+|\d+)(?:[,.](\d{1,2}))?\b/,
];

const INCOME = /\b(recebi|ganhei|entrou|entrada|recebimento|caiu|vendi|reembolso|salário|salario)\b/;
const TRANSFER = /\b(transferi|transferência|transferencia)\b/;
const VERBS = /\b(gastei|paguei|comprei|recebi|ganhei|entrou|caiu|vendi|transferi|foi|deu|custou|lança|lançar|lance|anota|anotar|registra|registrar|uma despesa|uma receita|despesa|receita|de valor|no valor de|valor)\b/g;
const EDGE = new Set(["no", "na", "nos", "nas", "em", "de", "do", "da", "dos", "das", "com", "pra", "para", "pro", "o", "a", "os", "as",
  "um", "uma", "e", "por", "que", "hoje", "reais", "real", "centavos"]);

/** Frase falada → { kind, amount, description, date, installments } (só os campos que deu para entender). */
export function parseSpoken(text, today = f.today()) {
  let s = String(text || "").toLowerCase().replace(/[!?;:]/g, " ").replace(/\s+/g, " ").trim()
    .replace(/(\d+)(?:,(\d+))?\s+mil\b/g, (_, a, b) => String(Math.round(Number(`${a}.${b || 0}`) * 1000))); // "3 mil", "2,5 mil"
  s = ` ${wordsToDigits(s)} `;
  const out = {};

  const parc = s.match(/\b(?:em\s+)?(\d{1,3})\s*(?:x|vezes|parcelas)\b/);
  if (parc && Number(parc[1]) >= 2) { out.installments = Number(parc[1]); s = s.replace(parc[0], " "); }

  if (/\banteontem\b/.test(s)) { out.date = f.addDays(today, -2); s = s.replace(/\banteontem\b/, " "); }
  else if (/\bontem\b/.test(s)) { out.date = f.addDays(today, -1); s = s.replace(/\bontem\b/, " "); }
  else if (/\bhoje\b/.test(s)) { out.date = today; s = s.replace(/\bhoje\b/, " "); }
  else {
    const day = s.match(/\b(?:no\s+)?dia\s+(\d{1,2})\b/);
    if (day && Number(day[1]) >= 1 && Number(day[1]) <= 31) {
      const start = f.monthStart(today);
      const last = Number(f.monthEnd(today).slice(8, 10));
      out.date = `${start.slice(0, 8)}${String(Math.min(Number(day[1]), last)).padStart(2, "0")}`;
      s = s.replace(day[0], " ");
    }
  }

  for (const re of AMOUNT) {
    const m = s.match(re);
    if (!m) continue;
    const value = num(m[1], m[2]);
    if (value > 0) { out.amount = Math.round(value * 100) / 100; s = s.replace(m[0], " "); }
    break;
  }

  out.kind = TRANSFER.test(s) ? "transferencia" : INCOME.test(s) ? "receita" : "despesa";
  if (out.kind !== "despesa") delete out.installments;

  s = s.replace(VERBS, " ").replace(/\s+/g, " ").replace(/\b(?:de|do|da|no|na|em|com|por)\s+(?=(?:de|para|pra|pro|no|na|em|com)\b)/g, "");
  const words = s.replace(/r\$/g, " ").replace(/[.,]/g, " ").split(/\s+/).filter(Boolean);
  while (words.length && EDGE.has(words[0])) words.shift();
  while (words.length && EDGE.has(words.at(-1))) words.pop();
  const desc = words.join(" ").slice(0, 120);
  if (desc) out.description = desc.charAt(0).toUpperCase() + desc.slice(1);
  return out;
}
