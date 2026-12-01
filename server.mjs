import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { generateSummary } from "./api/gemini.mjs";

try {
  process.loadEnvFile(fileURLToPath(new URL(".env", import.meta.url)));
} catch (error) {
  if (error.code !== "ENOENT") throw error;
}

const host = "127.0.0.1:4173";
const origin = `http://${host}`;
const key = process.env.GEMINI_API_KEY?.trim();
const maxPayload = 4096;
const assetTypes = { html: "text/html; charset=utf-8", css: "text/css; charset=utf-8", js: "text/javascript; charset=utf-8", mjs: "text/javascript; charset=utf-8", woff2: "font/woff2" };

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
  const { status, body } = await generateSummary(data, key);
  json(response, status, body);
}

createServer(async (request, response) => {
  response.setHeader("X-Content-Type-Options", "nosniff");
  if (request.headers.host !== host) return json(response, 403, { error: "Endereço local inválido." });

  const path = request.url.split("?", 1)[0];
  if (path === "/api/gemini-summary") return summarize(request, response);
  const asset = path === "/" ? "/index.html" : path;
  const allowed = asset === "/index.html" || asset === "/motion-lab.html" || /^\/(?:src\/[\w-]+\.m?js|styles\/[\w-]+\.css|assets\/fonts\/[\w-]+\.woff2)$/.test(asset);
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
