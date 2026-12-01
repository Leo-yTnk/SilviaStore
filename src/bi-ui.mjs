import { formatDay } from "./csv.mjs";
import { difference, isoDay, metrics } from "./metrics.mjs";
import { allowsMotion, duration, interpolate, play, reveal } from "./motion.mjs";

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

const kpiStates = new WeakMap();

export function kpi(key, current, previous, featured = false, existing) {
  const [title, kind, , hint] = metrics[key];
  const card = existing ?? el("article");
  card.dataset.metric = key;
  const state = kpiStates.get(card);
  if (state && state.current === current && state.previous === previous && state.featured === featured) return card;
  state?.stop?.(false);
  card.className = "bi-kpi" + (featured ? " featured" : "");
  card.replaceChildren(el("h3", title));
  const now = { displayed: current, current, previous, featured, trend: "" };
  kpiStates.set(card, now);
  if (current === null) {
    card.append(el("strong", "Dados insuficientes", "missing"), el("small", hint, "muted"));
    return card;
  }
  const strong = el("strong");
  const visual = el("span", valueOf(current, kind));
  visual.setAttribute("aria-hidden", "true");
  strong.append(el("span", valueOf(current, kind), "motion-visually-hidden"), visual);
  card.append(strong);
  if (state?.displayed != null && state.displayed !== current && card.getClientRects().length) {
    now.stop = interpolate(state.displayed, current, value => {
      now.displayed = value;
      visual.textContent = valueOf(kind === "number" ? Math.round(value * 10000) / 10000 : value, kind);
    });
  }
  const delta = difference(current, previous);
  if (delta) {
    const absolute = kind === "percent" ? (delta.absolute > 0 ? "+" : "") + number.format(delta.absolute * 100) + " p.p." :
      signed(delta.absolute, kind);
    const relative = delta.relative === null ? "base anterior zero" : signed(delta.relative, "percent");
    const direction = ["fee", "feeRate", "lowStock", "discountRate", "discounts", "cmv"].includes(key) ? -1 : 1;
    const arrow = delta.absolute > 0 ? "↑ " : delta.absolute < 0 ? "↓ " : "→ ";
    const trend = el("small", arrow + absolute + " · " + relative, Math.sign(delta.absolute) * direction > 0 ? "positive" :
      delta.absolute === 0 ? "muted" : "negative");
    now.trend = trend.textContent;
    card.append(trend);
    if (state?.trend && state.trend !== now.trend && card.getClientRects().length) reveal(trend);
  } else if (previous === null) card.append(el("small", "Comparação indisponível", "muted"));
  return card;
}

export function updateKpis(container, keys, current, previous) {
  const existing = new Map([...container.children].map(card => [card.dataset.metric, card]));
  const wanted = new Set(keys);
  for (const [key, card] of existing) {
    if (!wanted.has(key)) {
      kpiStates.get(card)?.stop?.(false);
      card.remove();
    }
  }
  keys.forEach((key, index) => {
    const card = kpi(key, current[key], previous?.[key], index === 0, existing.get(key));
    if (container.children[index] !== card) container.insertBefore(card, container.children[index] ?? null);
  });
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
  for (const { key, label, value } of entries) {
    const line = el("li");
    line.dataset.rank = JSON.stringify(key ?? label);
    line.append(el("span", label), el("strong", valueOf(value, kind)));
    if (value !== null) {
      const bar = el("meter");
      bar.max = max;
      bar.value = Math.abs(value);
      bar.setAttribute("aria-label", label + " · " + valueOf(value, kind));
      bar.className = "motion-visually-hidden";
      const track = el("span", null, "bi-bar-track");
      const fill = el("span", null, "bi-bar-fill");
      track.setAttribute("aria-hidden", "true");
      fill.style.transform = "scaleX(" + Math.abs(value) / max + ")";
      track.append(fill);
      line.append(bar, track);
    }
    list.append(line);
  }
  return list;
}

export function replaceRankPanels(container, ...nodes) {
  const before = new Map();
  const canAnimate = allowsMotion() && container.getClientRects().length > 0;
  const snapshot = (element, read) => {
    for (const panel of element.querySelectorAll(".bi-chart")) {
      const title = panel.querySelector(":scope > h3")?.textContent;
      for (const row of panel.querySelectorAll(":scope > .bi-bars > [data-rank]")) {
        if (row.getClientRects().length) read(JSON.stringify([title, row.dataset.rank]), row);
      }
    }
  };
  if (canAnimate) snapshot(container, (key, row) => {
    const fill = row.querySelector(".bi-bar-fill");
    before.set(key, { top: row.getBoundingClientRect().top, fill: fill && getComputedStyle(fill).transform });
  });
  container.replaceChildren(...nodes);
  if (!before.size) return;
  const updates = [];
  snapshot(container, (key, row) => {
    const old = before.get(key);
    if (!old) return;
    const fill = row.querySelector(".bi-bar-fill");
    updates.push({ row, dy: old.top - row.getBoundingClientRect().top, fill,
      previous: old.fill, next: fill && getComputedStyle(fill).transform });
  });
  for (const { row, dy, fill, previous, next } of updates) {
    if (Math.abs(dy) >= 1 && Math.abs(dy) < 160) play(row, [{ translate: "0 " + dy + "px" }, { translate: "0 0" }],
      { duration: duration.layout });
    if (fill && previous && previous !== next) play(fill, [{ transform: previous }, { transform: next }],
      { duration: duration.fast });
  }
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
  chart.dataset.scale = JSON.stringify([bucket, kind, titles, width, low, high]);
  const hint = "Passe o cursor ou use Tab para consultar os valores.";
  const title = el("p", hint, "muted bi-chart-note");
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

  const crosshair = svg("line", { class: "bi-crosshair", y1: top, y2: bottom, visibility: "hidden", "aria-hidden": "true" });
  chart.append(crosshair);
  function indicate(px, text) {
    crosshair.setAttribute("x1", px);
    crosshair.setAttribute("x2", px);
    crosshair.setAttribute("visibility", "visible");
    title.textContent = text;
  }

  function clearPointer() {
    const focused = document.activeElement;
    if (chart.contains(focused) && focused.matches(".point")) {
      indicate(focused.getAttribute("cx"), focused.getAttribute("aria-label"));
      return;
    }
    crosshair.setAttribute("visibility", "hidden");
    title.textContent = hint;
  }

  let hoveredIndex = -1;
  chart.addEventListener("pointermove", event => {
    const matrix = chart.getScreenCTM();
    if (!matrix) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    if (point.x < left || point.x > right || point.y < top || point.y > bottom) {
      if (hoveredIndex !== -1) clearPointer();
      hoveredIndex = -1;
      return;
    }
    const index = Math.round((point.x - left) / (right - left) * (rows.length - 1));
    if (index === hoveredIndex) return;
    hoveredIndex = index;
    const row = rows[index];
    const details = keys.map(key => {
      const item = row[key];
      const series = titles[key === "current" ? 0 : 1];
      return item ? series + " · " + formatDay(item.day) + " · " +
        (item.value == null ? "Sem dados" : valueOf(item.value, kind)) : null;
    }).filter(Boolean);
    indicate(x(index), details.join("  |  "));
  });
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
      const segmentKey = key + ":" + points.map(point => point.day).join(",");
      if (!earlier && points.length > 1) {
        chart.append(svg("polygon", { points: [points[0].px + "," + y(0), ...vertices, points.at(-1).px + "," + y(0)].join(" "), class: "area", "data-segment": "area:" + segmentKey }));
      }
      chart.append(svg("polyline", { points: vertices.join(" "), class: "series" + (earlier ? " previous" : ""), "data-segment": segmentKey }));
      for (const { day, value, px, py } of points) {
        const text = titles[titleIndex] + " · " + formatDay(day) + " · " + valueOf(value, kind);
        const circle = svg("circle", { cx: px, cy: py, r: rows.length > 70 ? 2 : 4, tabindex: 0, "aria-label": text, class: "point" + (earlier ? " previous" : "") });
        circle.dataset.point = key + ":" + day;
        circle.append(svg("title", {}, text));
        for (const event of ["focus", "click"]) circle.addEventListener(event, () => {
          hoveredIndex = -1;
          indicate(px, text);
        });
        chart.append(circle);
      }
    }
  }
  chart.addEventListener("pointerleave", () => {
    hoveredIndex = -1;
    clearPointer();
  });
  chart.addEventListener("focusout", event => {
    if (!chart.contains(event.relatedTarget) && hoveredIndex === -1) {
      crosshair.setAttribute("visibility", "hidden");
      title.textContent = hint;
    }
  });
  const wrapper = el("div");
  const legend = el("div", null, "bi-legend muted");
  for (const key of keys) legend.append(el("span", titles[key === "current" ? 0 : 1]));
  const scroll = el("div", null, "bi-chart-scroll");
  scroll.append(chart);
  wrapper.append(scroll, legend, title);
  return wrapper;
}

const runningCharts = new WeakMap();

export function replaceTrend(container, next, metric) {
  const old = container.querySelector(".bi-plot"), chart = next.querySelector(".bi-plot");
  const focused = old?.contains(document.activeElement) ? document.activeElement.dataset.point : null;
  const sameMetric = container.dataset.metric === metric;
  const hadComparison = old?.querySelector(".series.previous");
  const compare = chart?.querySelectorAll(".previous");
  runningCharts.get(container)?.(false);
  runningCharts.delete(container);
  container.dataset.metric = metric;
  container.replaceChildren(next);
  if (focused) [...container.querySelectorAll("[data-point]")].find(node => node.dataset.point === focused)?.focus({ preventScroll: true });
  if (!chart || !old || !chart.getClientRects().length || !allowsMotion()) return;

  if (!sameMetric || old.dataset.scale !== chart.dataset.scale) {
    reveal(chart);
    return;
  }
  const readPoints = node => node.getAttribute("points").trim().split(/[ ,]+/).map(Number);
  const before = new Map([...old.querySelectorAll("[data-segment]")].map(node => [node.dataset.segment, readPoints(node)]));
  const shapeChanges = [];
  for (const node of chart.querySelectorAll("[data-segment]")) {
    const previous = before.get(node.dataset.segment);
    const final = readPoints(node);
    if (previous?.length === final.length && final.some((value, i) => value !== previous[i])) {
      shapeChanges.push({ node, previous, final });
    }
  }
  if (shapeChanges.length) runningCharts.set(container, interpolate(0, 1, t => {
    if (t === 1) runningCharts.delete(container);
    for (const { node, previous, final } of shapeChanges) {
      const points = t === 1 ? final : final.map((end, i) => previous[i] + (end - previous[i]) * t);
      node.setAttribute("points", points.join(" "));
    }
  }, duration.fast));
  if (!hadComparison && compare?.length) {
    for (const line of chart.querySelectorAll(".series.previous")) play(line, [{ opacity: 0 }, { opacity: 1 }], { duration: duration.fast });
  }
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
