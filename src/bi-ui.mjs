import { formatDay } from "./csv.mjs";
import { difference, isoDay, metrics } from "./metrics.mjs";

export const $ = id => document.getElementById(id);
export function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (className) node.className = className;
  return node;
}
export const empty = text => el("p", text, "bi-empty-message");
const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const number = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 4 });
const decimal = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 2 });
const compact = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });
export const valueOf = (value, kind) => value === null || value === undefined ? "—" :
  kind === "money" ? money.format(value / 100) : kind === "percent" ? percent.format(value) : kind === "decimal" ? decimal.format(value) : number.format(value);
const signed = (value, kind) => (value > 0 ? "+" : "") + valueOf(value, kind);

export function kpi(key, current, previous, featured = false) {
  const [title, kind, , hint] = metrics[key];
  const card = el("article", null, "bi-kpi" + (featured ? " featured" : ""));
  card.append(el("h3", title));
  if (current === null) {
    card.append(el("strong", "Dados insuficientes", "missing"), el("small", hint, "muted"));
    return card;
  }
  card.append(el("strong", valueOf(current, kind)));
  const delta = difference(current, previous);
  if (delta) {
    const absolute = kind === "percent" ? (delta.absolute > 0 ? "+" : "") + number.format(delta.absolute * 100) + " p.p." :
      signed(delta.absolute, kind);
    const relative = delta.relative === null ? "base anterior zero" : signed(delta.relative, "percent");
    const direction = ["fee", "feeRate", "lowStock", "discountRate", "discounts", "cmv"].includes(key) ? -1 : 1;
    card.append(el("small", absolute + " · " + relative, Math.sign(delta.absolute) * direction > 0 ? "positive" :
      delta.absolute === 0 ? "muted" : "negative"));
  } else if (previous === null) card.append(el("small", "Comparação indisponível", "muted"));
  return card;
}

export function panel(title, body, wide = false) {
  const node = el("article", null, "panel bi-chart" + (wide ? " bi-wide" : ""));
  node.append(el("h3", title), body);
  return node;
}

export function table(headers, rows, message = "Dados insuficientes para este período.") {
  if (!rows.length) return empty(message);
  const scroll = el("div", null, "scroll bi-tables");
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-label", headers.join(", "));
  const view = el("table");
  const heading = view.createTHead().insertRow();
  for (const name of headers) {
    const column = el("th", name);
    column.scope = "col";
    heading.append(column);
  }
  const body = view.createTBody();
  for (const cells of rows) {
    const row = body.insertRow();
    for (const content of cells) {
      const cell = row.insertCell();
      if (content instanceof Node) cell.append(content);
      else cell.textContent = content;
    }
  }
  scroll.append(view);
  return scroll;
}

export function bars(entries, kind, message) {
  if (!entries.length) return empty(message);
  const max = Math.max(1, ...entries.map(row => Math.abs(row.value ?? 0)));
  const list = el("ol", null, "bi-bars");
  for (const { label, value } of entries) {
    const line = el("li");
    line.append(el("span", label), el("strong", valueOf(value, kind)));
    if (value !== null) {
      const bar = el("meter");
      bar.max = max;
      bar.value = Math.abs(value);
      bar.setAttribute("aria-label", label + " · " + valueOf(value, kind));
      line.append(bar);
    }
    list.append(line);
  }
  return list;
}

function svg(tag, attributes, value) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, attr] of Object.entries(attributes)) node.setAttribute(key, attr);
  if (value !== undefined) node.textContent = value;
  return node;
}

export function timeChart(rows, kind, bucket, titles = ["Período selecionado", "Período de comparação"]) {
  const keys = ["current", "previous"].filter(key => rows.some(row => row[key]?.value != null));
  const values = rows.flatMap(row => keys.map(key => row[key]?.value)).filter(value => value != null);
  if (!values.length) return empty("Dados insuficientes para traçar esta série no período selecionado.");
  const high = Math.max(0, ...values), low = Math.min(0, ...values);
  const span = high - low || 1;
  const small = matchMedia("(max-width: 540px)").matches;
  const width = small ? 380 : 900;
  const left = small ? 64 : 84, right = width - (small ? 22 : 36), top = 16, bottom = 214;
  const x = i => left + (right - left) * (rows.length === 1 ? .5 : i / (rows.length - 1));
  const y = value => bottom - (value - low) / span * (bottom - top);
  const chart = svg("svg", { viewBox: "0 0 " + width + " 250", class: "bi-plot", role: "group", "aria-label": "Série histórica interativa" });
  const title = el("p", "Passe o cursor ou use Tab para consultar os valores.", "muted bi-chart-note");
  for (let index = 0; index < 5; index++) {
    const value = low + (high - low || 1) * index / 4;
    if (index && high === low) break;
    const py = y(value);
    chart.append(svg("line", { x1: left, x2: width - 24, y1: py, y2: py, class: "guide" }),
      svg("text", { x: left - 9, y: py + 4, "text-anchor": "end" },
        kind === "money" ? "R$ " + compact.format(value / 100) : kind === "percent" ? valueOf(value, kind) : compact.format(value)));
  }
  const labelDay = day => bucket === "month" ? isoDay(day).slice(0, 7).split("-").reverse().join("/") : formatDay(day).slice(0, 5);
  const labels = Math.min(small ? 4 : 6, rows.length);
  const labelIndices = new Set(Array.from({ length: labels }, (_, i) =>
    rows.length === 1 ? 0 : Math.round(i * (rows.length - 1) / (labels - 1))));
  for (const i of labelIndices) {
    const point = rows[i].current ?? rows[i].previous;
    chart.append(svg("text", { x: x(i), y: 241, "text-anchor": "middle" }, labelDay(point.day)));
  }

  for (const key of keys) {
    const earlier = key === "previous";
    const titleIndex = earlier ? 1 : 0;
    const segments = [];
    let segment = [];
    rows.forEach((row, i) => {
      const point = row[key];
      if (point?.value != null) segment.push({ ...point, px: x(i), py: y(point.value) });
      else if (segment.length) {
        segments.push(segment);
        segment = [];
      }
    });
    if (segment.length) segments.push(segment);
    for (const points of segments) {
      const vertices = points.map(({ px, py }) => px + "," + py);
      if (!earlier && points.length > 1) {
        chart.append(svg("polygon", { points: [points[0].px + "," + y(0), ...vertices, points.at(-1).px + "," + y(0)].join(" "), class: "area" }));
      }
      chart.append(svg("polyline", { points: vertices.join(" "), class: "series" + (earlier ? " previous" : "") }));
      for (const { day, value, px, py } of points) {
        const text = titles[titleIndex] + " · " + formatDay(day) + " · " + valueOf(value, kind);
        const circle = svg("circle", { cx: px, cy: py, r: rows.length > 70 ? 2 : 4, tabindex: 0, "aria-label": text, class: "point" + (earlier ? " previous" : "") });
        circle.append(svg("title", {}, text));
        for (const event of ["pointerenter", "focus", "click"]) circle.addEventListener(event, () => { title.textContent = text; });
        chart.append(circle);
      }
    }
  }
  const wrapper = el("div");
  const legend = el("div", null, "bi-legend muted");
  for (const key of keys) legend.append(el("span", titles[key === "current" ? 0 : 1]));
  const scroll = el("div", null, "bi-chart-scroll");
  scroll.append(chart);
  wrapper.append(scroll, legend, title);
  return wrapper;
}

export function heatmap(heat) {
  if (!heat.length) return empty("Importe o horário de todos os cupons para visualizar o mapa.");
  const max = Math.max(1, ...heat.flatMap(row => row.values));
  const headers = ["Dia", ...Array.from({ length: 24 }, (_, i) => i + "h")];
  const view = table(headers, heat.map(row => [row.label, ...row.values.map(String)]));
  view.classList.add("bi-heat");
  view.querySelectorAll("tbody tr").forEach((row, i) => [...row.cells].slice(1).forEach((cell, hour) => {
    const value = heat[i].values[hour];
    cell.dataset.heat = Math.ceil(3 * value / max);
    cell.title = heat[i].label + " · " + hour + "h · " + value + " cupons";
  }));
  return view;
}

export const rangeText = range => formatDay(range.start) + " a " + formatDay(range.end);
export const dateTime = value => new Intl.DateTimeFormat("pt-BR", {
  dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo"
}).format(new Date(value));
