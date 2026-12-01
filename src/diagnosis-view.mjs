import { priorities, sections, validateDiagnosis } from "./diagnosis-contract.mjs";
import { metrics } from "./metrics.mjs";
import { $, el, empty, rangeText, valueOf } from "./bi-ui.mjs";
import { store } from "./bi-store.mjs";
import { reveal, setBusy } from "./motion.mjs";

const button = $("gemini-generate");
const status = $("gemini-status");
const cancel = $("gemini-cancel");
const cloud = !!document.querySelector('meta[name="silvia-runtime"][content="cloudflare"]');
const server = cloud || location.origin === "http://127.0.0.1:4173";
let controller, selected, signature, loaded;

function list(items) {
  const node = el("ul");
  for (const item of items) node.append(el("li", item));
  return node;
}

function evidence(row, input) {
  const [label, kind] = metrics[row.evidence];
  if (row.basis === "lacuna") return label + " · Dados insuficientes.";
  const current = valueOf(input.current[row.evidence], kind);
  return label + " · " + current + (row.basis === "comparativo" ?
    " ante " + valueOf(input.previous[row.evidence], kind) + " no comparativo selecionado." : " no período selecionado.");
}

function actionList(rows, input, allowSaving) {
  const ordered = el("ol", null, "bi-alerts");
  for (const row of [...rows].sort((a, b) => Object.keys(priorities).indexOf(a.priority) - Object.keys(priorities).indexOf(b.priority))) {
    const item = el("li");
    const observed = evidence(row, input);
    item.append(el("small", priorities[row.priority]), el("strong", row.problem), el("p", observed, "muted"),
      el("p", row.action), el("p", "Impacto esperado · " + row.impact, "muted"),
      el("p", "Acompanhar · " + metrics[row.metric][0], "muted"));
    if (allowSaving) {
      const save = el("button", "Adicionar ao plano");
      const note = el("p", "", "muted");
      note.setAttribute("role", "status");
      save.addEventListener("click", async () => {
        save.disabled = true;
        try {
          await store.change(state => {
            const actions = state.actions ?? [];
            if (actions.some(action => action.action === row.action && action.observed === observed)) return state;
            return { ...state, actions: [...actions, { ...row, observed, done: false, id: crypto.randomUUID() }] };
          });
          note.textContent = "Ação incluída no plano.";
        } catch (error) {
          note.textContent = error.message;
          save.disabled = false;
        }
      });
      item.append(save, note);
    }
    ordered.append(item);
  }
  return rows.length ? ordered : empty("Nenhuma recomendação com evidência disponível.");
}

function details(diagnosis, input, allowSaving) {
  const content = el("div", null, "bi-diagnosis");
  for (const [key, title] of Object.entries(sections)) {
    const section = el("section");
    const value = diagnosis[key];
    section.append(el("h3", title), Array.isArray(value) ? value.length ? list(value) : empty("Sem observações para esta seção.") : el("p", value));
    content.append(section);
  }
  const actions = el("section");
  actions.append(el("h3", "Sugestões práticas e plano de ação priorizado"), actionList(diagnosis.actions, input, allowSaving));
  const indicators = el("section");
  indicators.append(el("h3", "Indicadores a acompanhar"), diagnosis.indicators.length ?
    list(diagnosis.indicators.map(key => metrics[key][0])) : empty("Nenhum indicador adicional sugerido."));
  content.append(actions, indicators);
  return content;
}

function renderActions() {
  const actions = store.state.actions ?? [];
  $("bi-actions").replaceChildren(...(actions.length ? actions.map(action => {
    const row = el("article", null, "bi-action-row");
    const label = el("label");
    const toggle = el("input");
    toggle.type = "checkbox";
    toggle.checked = action.done;
    label.append(toggle, "Concluída");
    const note = el("p", "", "muted");
    note.setAttribute("role", "status");
    toggle.addEventListener("change", async () => {
      const done = toggle.checked;
      try {
        await store.change(state => ({ ...state, actions: state.actions.map(item => item.id === action.id ? { ...item, done } : item) }));
      } catch (error) {
        note.textContent = error.message;
        toggle.checked = action.done;
      }
    });
    row.append(el("strong", action.action), el("p", action.observed, "muted"),
      el("p", "Prioridade " + priorities[action.priority].toLowerCase() + " · " + metrics[action.metric][0], "muted"), label, note);
    return row;
  }) : [empty("As recomendações adicionadas aparecerão aqui.")]));
}

function renderIntelligence() {
  const area = $("intelligence-content");
  if (!loaded) {
    const blank = el("div", null, "panel bi-stack");
    const link = el("a", "Abrir Visão geral", "button primary");
    link.href = "#inicio";
    blank.append(el("h2", "Diagnóstico do período"), el("p", "Gere o diagnóstico na Visão geral para revisar as evidências e selecionar ações.", "muted"), link);
    area.replaceChildren(blank);
    return;
  }
  const card = el("div", null, "panel bi-stack");
  card.append(el("p", loaded.range, "muted"), details(loaded.diagnosis, loaded.input, true));
  area.replaceChildren(card);
}

export function updateDiagnosis(selection) {
  const input = selection ? { current: selection.current.values, previous: selection.previous?.values ?? null } : null;
  const next = selection ? JSON.stringify([selection.current.range, selection.previous?.range, input]) : null;
  if (next === signature) return;
  signature = next;
  controller?.abort();
  controller = null;
  cancel.hidden = true;
  loaded = null;
  selected = selection ? { input, range: rangeText(selection.current.range) } : null;
  const available = input && Object.entries(input.current).some(([key, value]) => key !== "lowStock" && value !== null);
  button.disabled = !server || !available;
  status.textContent = !server ? "Abra pelo servidor da Loja Silvia para usar o Gemini." : available ?
    "Indicadores disponíveis para o período selecionado." : "Importe indicadores válidos no período para gerar o diagnóstico.";
  $("gemini-result").replaceChildren();
  $("gemini-result").hidden = true;
  renderIntelligence();
}

cancel.addEventListener("click", () => {
  controller?.abort();
  controller = null;
  button.disabled = false;
  button.focus();
  cancel.hidden = true;
  setBusy(status, "Geração do diagnóstico cancelada.");
});
button.addEventListener("click", async () => {
  if (!selected || controller) return;
  const request = new AbortController();
  const { input, range } = selected;
  controller = request;
  button.disabled = true;
  cancel.hidden = false;
  setBusy(status, "Gerando diagnóstico.", true);
  $("diagnostic").scrollIntoView({ block: "nearest" });
  try {
    const response = await fetch("./api/gemini-summary", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input), signal: request.signal
    });
    if (controller !== request) return;
    if (response.status === 401 && cloud) {
      location.replace("/login");
      return;
    }
    const payload = await response.json().catch(() => null);
    if (controller !== request) return;
    const diagnosis = response.ok ? validateDiagnosis(payload?.diagnosis, input) : null;
    if (!diagnosis) {
      setBusy(status, payload?.error || "Não foi possível gerar um diagnóstico válido.");
      reveal(status);
      return;
    }
    loaded = { diagnosis, input, range };
    const link = el("a", "Revisar recomendações e criar plano", "button");
    link.href = "#inteligencia";
    const result = $("gemini-result");
    result.replaceChildren(details(diagnosis, input, false), link);
    result.hidden = false;
    status.textContent = range + " · Gerado com indicadores agregados do período.";
    renderIntelligence();
  } catch {
    if (controller === request) {
      setBusy(status, "Falha de conexão. Tente novamente.");
      reveal(status);
    }
  } finally {
    if (controller === request) {
      controller = null;
      button.disabled = false;
      if (document.activeElement === cancel) button.focus();
      cancel.hidden = true;
    }
  }
});

document.addEventListener("bi-updated", renderActions);
renderActions();
