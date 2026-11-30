import { metrics } from "./metrics.mjs";

const metricKeys = Object.keys(metrics);
const metricKeySchema = { type: "string", enum: metricKeys };
const text = { type: "string" };
const list = { type: "array", items: text, maxItems: 5 };

export const sections = {
  executive: "Resumo executivo", diagnosis: "Diagnóstico geral", positives: "Pontos positivos",
  problems: "Problemas identificados", hypotheses: "Possíveis causas · hipóteses", opportunities: "Oportunidades comerciais"
};
export const priorities = { alta: "Alta", media: "Média", baixa: "Baixa" };

export const responseSchema = {
  type: "object",
  properties: {
    executive: text, diagnosis: text, positives: list, problems: list, hypotheses: list, opportunities: list,
    actions: {
      type: "array", maxItems: 5, items: {
        type: "object",
        properties: {
          problem: text, evidence: metricKeySchema, basis: { type: "string", enum: ["atual", "comparativo", "lacuna"] },
          action: text, priority: { type: "string", enum: Object.keys(priorities) }, impact: text, metric: metricKeySchema
        },
        required: ["problem", "evidence", "basis", "action", "priority", "impact", "metric"]
      }
    },
    indicators: { type: "array", maxItems: 7, items: metricKeySchema }
  },
  required: [...Object.keys(sections), "actions", "indicators"]
};

function isObject(value) { return !!value && typeof value === "object" && !Array.isArray(value); }
const safeText = value => typeof value === "string" && value.trim().length > 0 && value.length <= 650;
const validMetrics = input => isObject(input) && Object.entries(input).every(([key, value]) =>
  Object.hasOwn(metrics, key) && (value === null || (typeof value === "number" && Number.isFinite(value) && Math.abs(value) <= 1e15)));

export function diagnosisInput(body) {
  if (!isObject(body) || !validMetrics(body.current) || !(body.previous === null || validMetrics(body.previous)) ||
      !Object.values(body.current).some(value => value !== null) ||
      !Object.keys(body).every(key => ["current", "previous"].includes(key))) return null;
  return { current: body.current, previous: body.previous };
}

export function validateDiagnosis(value, input) {
  if (!isObject(value) || !safeText(value.executive) || !safeText(value.diagnosis)) return null;
  if (!["positives", "problems", "hypotheses", "opportunities"].every(key =>
    Array.isArray(value[key]) && value[key].length <= 5 && value[key].every(safeText))) return null;
  if (!Array.isArray(value.indicators) || value.indicators.length > 7 ||
      !value.indicators.every(key => Object.hasOwn(metrics, key))) return null;
  if (!Array.isArray(value.actions) || value.actions.length > 5) return null;
  for (const row of value.actions) {
    if (!isObject(row) || ![row.problem, row.action, row.impact].every(safeText) ||
        !Object.hasOwn(metrics, row.metric) || !Object.hasOwn(metrics, row.evidence) || !Object.hasOwn(priorities, row.priority)) return null;
    const now = input.current[row.evidence];
    const earlier = input.previous?.[row.evidence];
    if (row.basis === "atual" ? now == null : row.basis === "comparativo" ? now == null || earlier == null :
        row.basis !== "lacuna" || now != null) return null;
  }
  return value;
}
