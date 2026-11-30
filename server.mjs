import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";

try {
  process.loadEnvFile(fileURLToPath(new URL(".env", import.meta.url)));
} catch (error) {
  if (error.code !== "ENOENT") throw error;
}

const host = "127.0.0.1:4173";
const origin = `http://${host}`;
const key = process.env.GEMINI_API_KEY?.trim();
const model = "gemini-3.1-flash-lite";
const geminiUrl = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`;
const maxPayload = 1024;
const currency = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const assetTypes = { html: "text/html; charset=utf-8", css: "text/css; charset=utf-8", js: "text/javascript; charset=utf-8", woff2: "font/woff2" };

function json(response, status, body) {
  response.writeHead(status, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
  response.end(JSON.stringify(body));
}

async function summarize(request, response) {
  if (request.method !== "POST" || request.headers.origin !== origin) {
    return json(response, 403, { error: "Abra o resumo pela página local da Loja Silvia." });
  }
  const size = Number(request.headers["content-length"]);
  if (request.headers["content-type"] !== "application/json" || !Number.isInteger(size) || size < 1 || size > maxPayload) {
    request.resume();
    return json(response, 400, { error: "Indicadores de vendas inválidos." });
  }

  let data;
  try {
    let body = "";
    for await (const chunk of request.setEncoding("utf8")) body += chunk;
    data = JSON.parse(body);
  } catch {
    return json(response, 400, { error: "Indicadores de vendas inválidos." });
  }
  const { count, gross, net, fee, netCount, feeCount } = data ?? {};
  if (![count, gross, net, fee, netCount, feeCount].every(Number.isSafeInteger) ||
      count < 1 || gross < 0 || netCount < 0 || netCount > count || feeCount < 0 || feeCount > count) {
    return json(response, 400, { error: "Indicadores de vendas inválidos." });
  }
  if (!key) return json(response, 503, { error: "Configure GEMINI_API_KEY no arquivo .env e reinicie o servidor local." });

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
      return json(response, 502, { error });
    }
    const result = await upstream.json();
    const summary = result.candidates?.[0]?.content?.parts?.filter(part => !part.thought).map(part => part.text).join("").trim();
    if (!summary) return json(response, 502, { error: "O Gemini devolveu uma resposta vazia. Tente novamente." });
    json(response, 200, { summary });
  } catch (error) {
    const message = error.name === "TimeoutError" ? "O Gemini demorou para responder. Tente novamente." : "Falha ao conectar ao Gemini. Tente novamente.";
    json(response, 502, { error: message });
  }
}

createServer(async (request, response) => {
  response.setHeader("X-Content-Type-Options", "nosniff");
  if (request.headers.host !== host) return json(response, 403, { error: "Endereço local inválido." });

  const path = request.url.split("?", 1)[0];
  if (path === "/api/gemini-summary") return summarize(request, response);
  const asset = path === "/" ? "/index.html" : path;
  const allowed = asset === "/index.html" || /^\/(?:src\/[\w-]+\.js|styles\/[\w-]+\.css|assets\/fonts\/[\w-]+\.woff2)$/.test(asset);
  if (!allowed || !["GET", "HEAD"].includes(request.method)) {
    return json(response, 404, { error: "Página não encontrada." });
  }
  try {
    const bytes = await readFile(new URL(`.${asset}`, import.meta.url));
    response.writeHead(200, { "Content-Type": assetTypes[asset.split(".").pop()] });
    response.end(request.method === "HEAD" ? undefined : bytes);
  } catch {
    json(response, 404, { error: "Página não encontrada." });
  }
}).listen(4173, "127.0.0.1", () => console.log(`Loja Silvia disponível em ${origin}`));
