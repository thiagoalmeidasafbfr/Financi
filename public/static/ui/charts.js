// Gráficos em SVG próprios (sem biblioteca): barras lado a lado e linha. Tocar num ponto mostra os valores.
import { html, useLayoutEffect, useRef, useState } from "../vendor/preact-htm.js";
import * as f from "../lib/format.js";

/** Largura real do contêiner, para o texto do SVG ficar no tamanho certo em qualquer tela. */
function useWidth() {
  const ref = useRef(null);
  const [w, setW] = useState(640);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const update = () => setW(Math.max(260, Math.round(el.clientWidth || 640)));
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function scale(values, height, pad = 0.08) {
  let lo = Math.min(0, ...values);
  let hi = Math.max(0, ...values);
  if (hi === lo) hi = lo + 1;
  const span = hi - lo;
  hi += span * pad;
  if (lo < 0) lo -= span * pad;
  const y = (v) => height - ((v - lo) / (hi - lo)) * height;
  return { y, lo, hi };
}
const short = (v) => {
  const a = Math.abs(v);
  if (a >= 1e6) return `${(v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mi`;
  if (a >= 1e3) return `${(v / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mil`;
  return v.toLocaleString("pt-BR", { maximumFractionDigits: 0 });
};
function ticks(lo, hi, n = 3) {
  const step = (hi - lo) / n;
  return Array.from({ length: n + 1 }, (_, i) => lo + step * i);
}

/**
 * Barras lado a lado por período.
 * rows: [{ label, values: [a, b] }], series: [{ name, cls }]
 */
export function Bars({ rows, series, height = 180, onSelect, selected, initial }) {
  const [sel, setSel] = useState(initial ?? rows.length - 1);
  const [ref, W] = useWidth();
  const current = selected ?? sel;
  const H = height;
  const left = 44;
  const bottom = 22;
  const plotH = H - bottom;
  const all = rows.flatMap((r) => r.values);
  const { y, lo, hi } = scale(all, plotH);
  const band = (W - left) / Math.max(rows.length, 1);
  const gap = Math.min(10, band * 0.18);
  const bw = Math.max(4, Math.min(28, (band - gap * 2) / series.length - 2));
  const labelEvery = Math.max(1, Math.ceil(26 / band));
  const pick = (i) => { setSel(i); onSelect?.(i); };
  const r = rows[current];
  return html`<div class="stack-sm" ref=${ref}>
    <svg class="chart" viewBox=${`0 0 ${W} ${H}`} role="img" aria-label=${series.map((s) => s.name).join(" e ")}>
      ${ticks(lo, hi).map((t) => html`<line class="grid-line" x1=${left} x2=${W} y1=${y(t)} y2=${y(t)} />
        <text x=${left - 6} y=${y(t) + 4} text-anchor="end">${short(t)}</text>`)}
      ${lo < 0 ? html`<line class="zero" x1=${left} x2=${W} y1=${y(0)} y2=${y(0)} />` : null}
      ${rows.map((row, i) => {
        const x0 = left + band * i;
        const groupW = series.length * (bw + 2);
        const start = x0 + (band - groupW) / 2;
        return html`<g>
          ${i === current ? html`<rect class="sel" x=${x0 + 2} y="0" width=${band - 4} height=${plotH} rx="6" />` : null}
          ${row.values.map((v, k) => html`<rect class=${series[k].cls} x=${start + k * (bw + 2)} y=${Math.min(y(v), y(0))}
            width=${bw} height=${Math.max(1, Math.abs(y(v) - y(0)))} rx="3" />`)}
          ${i % labelEvery === 0 || i === current ? html`<text x=${x0 + band / 2} y=${H - 6} text-anchor="middle">${row.label}</text>` : null}
          <rect class="hit" x=${x0} y="0" width=${band} height=${H} onClick=${() => pick(i)}><title>${row.title || row.label}</title></rect>
        </g>`;
      })}
    </svg>
    ${r ? html`<div class="chart-tip"><b>${r.title || r.label}</b>${series.map((s, k) => html`<span><i class=${`legend-dot ${s.cls}`}></i>${s.name}: <b class="money">${f.money(r.values[k])}</b></span>`)}
      ${r.extra || null}</div>` : null}
  </div>`;
}

/**
 * Linha (evolução do saldo). points: [{ label, value, title }].
 * future: a partir desse índice a linha é tracejada (previsto); começa selecionado nele (hoje).
 */
export function Line({ points, height = 170, future }) {
  const split = future !== undefined && future !== null && future < points.length - 1 ? future : null;
  const [sel, setSel] = useState(split ?? points.length - 1);
  const [ref, W] = useWidth();
  if (!points.length) return null;
  const H = height;
  const left = 52;
  const bottom = 22;
  const plotH = H - bottom - 6;
  const { y, lo, hi } = scale(points.map((p) => p.value), plotH, 0.12);
  const step = points.length > 1 ? (W - left - 12) / (points.length - 1) : 0;
  const x = (i) => left + 6 + step * i;
  const yy = (v) => y(v) + 6;
  const path = (from, to) => points.slice(from, to + 1).map((p, k) => `${k ? "L" : "M"}${x(from + k).toFixed(1)},${yy(p.value).toFixed(1)}`).join(" ");
  const d = path(0, split ?? points.length - 1);
  const ahead = split !== null ? path(split, points.length - 1) : null;
  const end = split ?? points.length - 1;
  const area = `${d} L${x(end)},${yy(Math.max(lo, 0))} L${x(0)},${yy(Math.max(lo, 0))} Z`;
  const p = points[sel];
  const every = Math.ceil(points.length / Math.max(4, Math.floor(W / 70)));
  return html`<div class="stack-sm" ref=${ref}>
    <svg class="chart" viewBox=${`0 0 ${W} ${H}`} role="img" aria-label="Evolução">
      ${ticks(lo, hi).map((t) => html`<line class="grid-line" x1=${left} x2=${W} y1=${yy(t)} y2=${yy(t)} />
        <text x=${left - 6} y=${yy(t) + 4} text-anchor="end">${short(t)}</text>`)}
      ${lo < 0 ? html`<line class="zero" x1=${left} x2=${W} y1=${yy(0)} y2=${yy(0)} />` : null}
      <path class="area" d=${area} /><path class="line" d=${d} />${ahead ? html`<path class="line future" d=${ahead} />` : null}
      ${points.map((pt, i) => html`<g>
        ${i % every === 0 || i === points.length - 1 ? html`<text x=${x(i)} y=${H - 4} text-anchor="middle">${pt.label}</text>` : null}
        ${i === sel ? html`<circle class="pt" cx=${x(i)} cy=${yy(pt.value)} r="4.5" />` : null}
        <rect class="hit" x=${x(i) - step / 2} y="0" width=${Math.max(step, 12)} height=${H} onClick=${() => setSel(i)}><title>${pt.title || pt.label}</title></rect>
      </g>`)}
    </svg>
    ${p ? html`<div class="chart-tip"><b>${p.title || p.label}</b><span class="money">${f.money(p.value)}</span></div>` : null}
  </div>`;
}

export const Legend = ({ series }) => html`<div class="legend">${series.map((s) => html`<span><i class=${`legend-dot ${s.cls}`}></i>${s.name}</span>`)}</div>`;

// cores das fatias: roxo, verde-limão, laranja, roxo escuro, coral e cinza (o resto)
export const DONUT_COLORS = ["var(--purple-400)", "var(--chart-a)", "var(--orange-400)", "var(--purple-700)", "var(--orange-600)", "var(--slate-200)"];

/**
 * Rosca com a participação de cada parte; no centro, o total.
 * parts: [{ label, value }] (já ordenadas; as que passam de 5 viram “Outras”).
 */
export function Donut({ parts, size = 168, stroke = 26, center, sub }) {
  const top = parts.slice(0, 5);
  const rest = parts.slice(5).reduce((t, p) => t + Number(p.value), 0);
  const items = rest > 0 ? [...top, { label: "Outras", value: rest }] : top;
  const total = items.reduce((t, p) => t + Math.max(0, Number(p.value)), 0) || 1;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return html`<div class="donut">
    <svg width=${size} height=${size} viewBox=${`0 0 ${size} ${size}`} role="img" aria-label="Participação por categoria">
      <g transform=${`rotate(-90 ${size / 2} ${size / 2})`}>
        <circle cx=${size / 2} cy=${size / 2} r=${r} fill="none" stroke="var(--track)" stroke-width=${stroke} />
        ${items.map((p, i) => {
          const len = (Math.max(0, Number(p.value)) / total) * c;
          const el = html`<circle cx=${size / 2} cy=${size / 2} r=${r} fill="none" stroke=${DONUT_COLORS[i % DONUT_COLORS.length]} stroke-width=${stroke}
            stroke-dasharray=${`${Math.max(0, len - 2)} ${c}`} stroke-dashoffset=${-offset}><title>${p.label}: ${f.money(p.value)}</title></circle>`;
          offset += len;
          return el;
        })}
      </g>
      ${center ? html`<text x="50%" y="48%" text-anchor="middle" class="donut-center">${center}</text>` : null}
      ${sub ? html`<text x="50%" y="62%" text-anchor="middle" class="donut-sub">${sub}</text>` : null}
    </svg>
    <div class="legend-list">${items.map((p, i) => html`<span><i class="legend-dot" style=${`background:${DONUT_COLORS[i % DONUT_COLORS.length]}`}></i>
      <span class="ellipsis">${p.label}</span><b class="money">${f.pct(Number(p.value) / total)}</b></span>`)}</div>
  </div>`;
}

/** Barrinhas de tendência (nos blocos coloridos): a última em destaque. */
export const MiniBars = ({ values }) => {
  const max = Math.max(...values.map((v) => Math.abs(Number(v))), 1);
  return html`<div class="mini-bars" aria-hidden="true">${values.map((v, i) => html`<i class=${i === values.length - 1 ? "on" : ""}
    style=${`height:${Math.max(8, (Math.abs(Number(v)) / max) * 100)}%`}></i>`)}</div>`;
};
