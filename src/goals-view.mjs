import { cents, formatDay } from "./csv.mjs";
import { goalKeys, metrics, monthKey, monthRange, monthlyProjection, periodFor, report, todaySP } from "./metrics.mjs";
import { store } from "./bi-store.mjs";
import { $, el, table, valueOf } from "./bi-ui.mjs";
import { duration, play } from "./motion.mjs";

const monthInput = $("goal-month");
monthInput.value = monthKey(todaySP());
for (const key of goalKeys) {
  const [title, kind] = metrics[key];
  const label = el("label", title + (kind === "money" ? " (R$)" : kind === "percent" ? " (%)" : ""));
  const input = el("input");
  input.name = key;
  input.inputMode = "decimal";
  input.autocomplete = "off";
  label.append(input);
  $("goal-fields").append(label);
}
const weekdayNames = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];
weekdayNames.forEach((name, day) => {
  const label = el("label");
  const input = el("input");
  input.type = "checkbox";
  input.value = day;
  label.append(input, name);
  $("goal-weekdays").append(label);
});

function fillForm() {
  const goals = store.state.goals[monthInput.value] ?? {};
  for (const input of $("goal-fields").querySelectorAll("input")) {
    const value = goals[input.name];
    const kind = metrics[input.name][1];
    input.value = value == null ? "" : String(kind === "money" ? value / 100 : kind === "percent" ? Math.round(value * 100000) / 1000 : value).replace(".", ",");
  }
  for (const input of $("goal-weekdays").querySelectorAll("input")) {
    input.checked = store.state.weekdays?.includes(Number(input.value)) ?? false;
  }
}

monthInput.addEventListener("change", fillForm);
fillForm();
$("goal-form").addEventListener("submit", async event => {
  event.preventDefault();
  const months = monthInput.value, target = $("goal-status");
  if (!monthRange(months)) {
    target.textContent = "Informe um mês válido.";
    return;
  }
  const goals = {};
  for (const input of $("goal-fields").querySelectorAll("input")) {
    const raw = input.value.trim();
    if (!raw) continue;
    const kind = metrics[input.name][1];
    const parsed = kind === "money" ? cents(raw) : /^\d+(?:[.,]\d{1,3})?$/.test(raw) ? Number(raw.replace(",", ".")) : null;
    if (parsed === null || parsed <= 0 || parsed > 1e10 || (kind === "percent" && parsed > 100) ||
        (input.name === "coupons" && !Number.isInteger(parsed))) {
      target.textContent = "Revise a meta de " + metrics[input.name][0].toLowerCase() + ".";
      input.focus();
      return;
    }
    goals[input.name] = kind === "percent" ? parsed / 100 : parsed;
  }
  const weekdays = [...$("goal-weekdays").querySelectorAll(":checked")].map(input => Number(input.value));
  const button = event.submitter;
  if (button) button.disabled = true;
  try {
    await store.change(state => {
      const next = { ...state.goals };
      if (Object.keys(goals).length) next[months] = goals;
      else delete next[months];
      return { ...state, goals: next, weekdays };
    });
    target.textContent = "Metas e calendário atualizados.";
  } catch (error) {
    target.textContent = error.message;
  } finally {
    if (button) button.disabled = false;
  }
});

export function showGoals(range, data, today) {
  const { goals, weekdays } = store.state;
  const month = monthKey(range.end), monthSpan = monthRange(month);
  const intersection = { start: Math.max(monthSpan.start, range.start), end: Math.min(monthSpan.end, range.end) };
  const monthLabel = month.slice(5) + "/" + month.slice(0, 4);
  const limits = goals[month] || {};
  const current = report(data, intersection).values;
  $("bi-goals-period").textContent = "Metas de " + monthLabel + " · Realizado entre " +
    formatDay(intersection.start) + " e " + formatDay(intersection.end) + ".";
  const projectedRange = periodFor("month", today);
  const first = data.items.reduce((lowest, row) => Math.min(lowest, row.day), Infinity);
  const projection = monthKey(today) === month ? monthlyProjection(report(data, projectedRange).values.revenue,
    monthSpan, today, weekdays, first === Infinity ? null : first) : null;
  const chart = $("bi-goals");
  const oldFills = new Map([...chart.querySelectorAll("[data-goal]")].filter(node => node.getClientRects().length)
    .map(node => [node.dataset.goal, getComputedStyle(node).transform]));
  const rows = goalKeys.filter(key => Object.hasOwn(limits, key)).map(key => {
    const [title, kind] = metrics[key];
    const value = current[key];
    const target = limits[key];
    const progress = el("div");
    if (value !== null) {
      const bar = el("progress");
      bar.value = Math.min(1, Math.max(0, value / target));
      bar.setAttribute("aria-label", title + " · " + valueOf(value / target, "percent"));
      bar.className = "motion-visually-hidden";
      const track = el("span", null, "bi-bar-track");
      const fill = el("span", null, "bi-bar-fill");
      track.setAttribute("aria-hidden", "true");
      fill.dataset.goal = month + ":" + key;
      fill.style.transform = "scaleX(" + bar.value + ")";
      track.append(fill);
      progress.append(el("span", valueOf(value / target, "percent")), bar, track);
    } else progress.append("Dados insuficientes");
    return [title, valueOf(value, kind), valueOf(target, kind), progress,
      valueOf(value === null ? null : Math.max(0, target - value), kind)];
  });
  $("bi-goals").replaceChildren(table(["Indicador", "Realizado", "Meta", "Atingimento", "Restante"], rows, "Nenhuma meta cadastrada para este mês."));
  const shifts = [...chart.querySelectorAll("[data-goal]")].map(node => ({
    node, previous: oldFills.get(node.dataset.goal), next: getComputedStyle(node).transform
  }));
  for (const { node, previous, next } of shifts) {
    if (previous && previous !== next) play(node, [{ transform: previous }, { transform: next }], { duration: duration.fast });
  }
  if (projection) $("bi-goals").append(el("p", "Fechamento estimado com base no mês até hoje: " +
    valueOf(projection.value, "money") + " · " + projection.through + " dia(s) previstos transcorridos e " +
    projection.remaining + " restante(s), pelo calendário configurado.", "muted subtitle"));
  else if (monthKey(today) === month) $("bi-goals").append(el("p", "Projeção indisponível. É preciso informar os dias de operação e importar os dados comerciais desde o início do mês.", "muted subtitle"));

  const history = Object.keys(goals).sort().reverse().flatMap(month => {
    const values = report(data, monthRange(month)).values;
    return goalKeys.filter(key => Object.hasOwn(goals[month], key)).map(key => {
      const [title, kind] = metrics[key];
      const actual = values[key], target = goals[month][key];
      return [month.slice(5) + "/" + month.slice(0, 4), title, valueOf(target, kind), valueOf(actual, kind),
        valueOf(actual === null ? null : actual / target, "percent")];
    });
  });
  $("goal-history").replaceChildren(table(["Mês", "Indicador", "Meta", "Realizado", "Atingimento"], history, "Sem metas cadastradas."));
  return { projection, target: limits.revenue ?? null };
}
