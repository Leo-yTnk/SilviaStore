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
  const coverage = (n) => `${n} de ${count} vendas`;
  const comparable = feeCount === count && netCount === count;
  const prompt = [
    "Você é um analista de gestão de uma pequena loja de varejo brasileira. Transforme os indicadores em um diagnóstico gerencial útil para a proprietária, com linguagem simples, objetiva e profissional.",
    "Escreva em português brasileiro, em texto simples (sem Markdown), usando exatamente estes quatro títulos em linhas separadas e uma linha em branco entre as seções:",
    "1. Resumo executivo — sintetize o volume de vendas, faturamento bruto, valor médio por registro de venda e os valores de taxas e líquido disponíveis.",
    "2. Diagnóstico — interprete os indicadores, a cobertura dos dados e o impacto das taxas, quando calculável. Destaque pontos de atenção e diferencie fatos de hipóteses.",
    "3. Sugestões prioritárias — apresente de 2 a 4 ações concretas, em ordem de prioridade (alta, média ou baixa), indicando o motivo e o que conferir ou acompanhar. Vincule cada ação a um dado ou limitação do relatório. Não dê conselhos genéricos nem prometa resultados.",
    "4. Dados a acompanhar — indique quais informações adicionais são necessárias para melhorar a próxima análise. Seja breve; não repita as sugestões.",
    "Use somente os dados fornecidos. Não invente metas, histórico, tendências, sazonalidade, produtos, margens, custos, percentuais ou causas. Sem comparativo, não classifique o faturamento como bom ou ruim. Não trate líquido do CSV como lucro nem como recebimento confirmado. Se faltarem registros de taxas ou líquido, identifique os valores como parciais ou indisponíveis e não extrapole. Não compare totais com coberturas diferentes nem calcule taxa efetiva a partir de dados parciais.",
    "Limite a resposta a aproximadamente 250 palavras. Use frases curtas e ações em linhas separadas.",
    `Registros de venda incluídos: ${count}. Bruto: ${currency.format(gross / 100)}. Valor médio bruto por registro: ${currency.format(gross / count / 100)}.`,
    `Taxas no CSV: ${valueWithCoverage(fee, feeCount)}. Cobertura de taxas: ${coverage(feeCount)}. Líquido no CSV: ${valueWithCoverage(net, netCount)}. Cobertura do líquido: ${coverage(netCount)}.`,
    `Taxa efetiva sobre o bruto: ${feeCount === count && gross > 0 ? new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 2 }).format(fee / gross) : "indisponível (cobertura incompleta ou bruto zero)"}.`,
    `Conferência bruto menos taxas versus líquido: ${comparable ? (gross - fee === net ? "totais conciliam aritmeticamente" : "totais não conciliam aritmeticamente; conferir outras deduções, ajustes e origem dos campos") : "indisponível (cobertura incompleta)"}. Isso não comprova recebimento bancário.`
  ].join("\n");

  try {
    const upstream = await fetch(geminiUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-goog-api-key": key },
      body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }], generationConfig: { maxOutputTokens: 1600 } }),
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
