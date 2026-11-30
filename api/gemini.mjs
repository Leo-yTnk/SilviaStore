const model = "gemini-3.1-flash-lite";
const geminiUrl = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`;
const currency = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

const result = (status, body) => ({ status, body });

export async function generateSummary(data, key) {
  const { count, gross, net, fee, netCount, feeCount } = data ?? {};
  if (![count, gross, net, fee, netCount, feeCount].every(Number.isSafeInteger) ||
      count < 1 || gross < 0 || netCount < 0 || netCount > count || feeCount < 0 || feeCount > count) {
    return result(400, { error: "Indicadores de vendas inválidos." });
  }
  if (!key) return result(503, { error: "A chave GEMINI_API_KEY precisa ser configurada no servidor." });

  const valueWithCoverage = (amount, coverage) => coverage ? `${currency.format(amount / 100)} (${coverage} de ${count} vendas)` : "indisponível";
  const prompt = [
    "Resuma o relatório em português brasileiro em até três frases curtas e sem Markdown.",
    "Use apenas os indicadores fornecidos. Identifique valores parcial ou totalmente indisponíveis. O líquido do CSV não comprova recebimento.",
    `Vendas incluídas: ${count}. Bruto: ${currency.format(gross / 100)}.`,
    `Taxas no CSV: ${valueWithCoverage(fee, feeCount)}. Líquido no CSV: ${valueWithCoverage(net, netCount)}.`
  ].join("\n");

  try {
    const upstream = await fetch(geminiUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-goog-api-key": key },
      body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }], generationConfig: { maxOutputTokens: 800 } }),
      signal: AbortSignal.timeout(20000)
    });
    if (!upstream.ok) {
      const error = upstream.status === 429 ? "O Gemini atingiu o limite de uso. Tente mais tarde." :
        [400, 401, 403].includes(upstream.status) ? "O Gemini recusou a chamada. Confira a chave e as permissões do projeto." :
          "O Gemini está indisponível. Tente novamente.";
      return result(502, { error });
    }
    const payload = await upstream.json();
    const summary = payload.candidates?.[0]?.content?.parts?.filter(part => !part.thought).map(part => part.text).join("").trim();
    if (!summary) return result(502, { error: "O Gemini devolveu uma resposta vazia. Tente novamente." });
    return result(200, { summary });
  } catch (error) {
    const message = error.name === "TimeoutError" ? "O Gemini demorou para responder. Tente novamente." : "Falha ao conectar ao Gemini. Tente novamente.";
    return result(502, { error: message });
  }
}
