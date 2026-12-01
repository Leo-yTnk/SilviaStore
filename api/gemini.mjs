import { diagnosisInput, responseSchema, validateDiagnosis } from "../src/diagnosis-contract.mjs";
import { difference, metrics } from "../src/metrics.mjs";

const model = "gemini-3.1-flash-lite";
const geminiUrl = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`;
const result = (status, body) => ({ status, body });

export async function generateSummary(data, key) {
  const input = diagnosisInput(data);
  if (!input) return result(400, { error: "Indicadores de vendas inválidos." });
  if (!key?.trim()) return result(503, { error: "Configure GEMINI_API_KEY no servidor para usar o diagnóstico." });

  const aggregates = Object.fromEntries(Object.entries(metrics).map(([id, [label, unit]]) => {
    const current = input.current[id] ?? null;
    const previous = input.previous?.[id] ?? null;
    const delta = difference(current, previous);
    const toDisplayUnit = value => value === null ? null : unit === "money" ? value / 100 : unit === "percent" ? value * 100 : value;
    return [id, { label, unit: unit === "money" ? "BRL" : unit === "percent" ? "%" : "unidades",
      current: toDisplayUnit(current), previous: toDisplayUnit(previous),
      ...(delta && { difference: toDisplayUnit(delta.absolute), changePercent: delta.relative === null ? null : delta.relative * 100 }) }];
  }));
  const prompt = [
    "Analise indicadores gerenciais de uma pequena loja em português brasileiro. Use exclusivamente os indicadores agregados fornecidos.",
    "Os períodos consideram os registros importados. Valor nulo significa falta de dados. Não conclua que períodos incompletos têm a mesma cobertura.",
    "Diferencie faturamento comercial bruto/líquido, bruto da operadora, recebimento previsto e lucro. Não extrapole custos, metas, devoluções, horários ou vendas.",
    "Executive: um resumo curto. Diagnosis: fatos e interpretação fundamentada. Positives/problems: só observações com dados; listas vazias são aceitas.",
    "Hypotheses: descreva possíveis causas como hipóteses, nunca causalidade comprovada. Opportunities: ações possíveis sem prometer resultado.",
    "Actions: até cinco recomendações em ordem de prioridade. Use evidence como a chave de um indicador real. Basis atual pede dado atual; comparativo pede os dois períodos; lacuna pede inexistência de dado atual.",
    "Impact: expectativa qualitativa, sem estimar percentuais ou prometer resultados. Metric: chave do indicador a acompanhar. Indicators: chaves relevantes.",
    "Os números serão exibidos separadamente na evidência das recomendações. Seja conciso. Responda em JSON conforme o esquema.",
    JSON.stringify(aggregates)
  ].join("\n");

  try {
    const upstream = await fetch(geminiUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-goog-api-key": key.trim() },
      body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }], generationConfig: {
        maxOutputTokens: 2200, responseMimeType: "application/json", responseJsonSchema: responseSchema
      } }),
      signal: AbortSignal.timeout(20000)
    });
    if (!upstream.ok) {
      const error = upstream.status === 429 ? "O Gemini atingiu o limite de uso. Tente mais tarde." :
        [400, 401, 403, 404].includes(upstream.status) ? "O Gemini recusou a chamada. Confira a configuração do modelo e da chave." :
          "O Gemini está indisponível. Tente novamente.";
      return result(502, { error });
    }
    const payload = await upstream.json();
    const serialized = payload.candidates?.[0]?.content?.parts?.filter(part => !part.thought).map(part => part.text).join("");
    let diagnosis;
    try { diagnosis = validateDiagnosis(JSON.parse(serialized), input); }
    catch { diagnosis = null; }
    if (!diagnosis) return result(502, { error: "O Gemini devolveu um diagnóstico incompleto ou sem evidência válida. Tente novamente." });
    return result(200, { diagnosis });
  } catch (error) {
    return result(502, { error: error.name === "TimeoutError" ?
      "O Gemini demorou para responder. Tente novamente." : "Falha ao conectar ao Gemini. Tente novamente." });
  }
}
