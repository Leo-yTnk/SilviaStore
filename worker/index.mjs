import { generateSummary } from "../api/gemini.mjs";

const cookieName = "__Host-silvia";
const jwt = /^[\w-]+\.[\w-]+\.[\w-]+$/;
const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const authActions = new Set(["/api/auth/login", "/api/auth/enroll", "/api/auth/verify", "/api/auth/logout"]);
const publicAssets = new Set(["/src/login.js", "/src/theme.js", "/src/motion.mjs", "/styles/motion.css", "/styles/system.css", "/styles/fonts.css",
  "/styles/login.css", "/assets/fonts/inter-latin.woff2", "/assets/fonts/inter-tight-latin.woff2"]);
const appAssets = new Set(["/src/shell.js", "/src/sales.js", "/src/account.js", "/styles/sales.css", "/styles/bi.css", "/styles/select.css",
  "/src/csv.mjs", "/src/imports.mjs", "/src/bi-store.mjs", "/src/metrics.mjs", "/src/bi-ui.mjs",
  "/src/data-view.mjs", "/src/goals-view.mjs", "/src/diagnosis-contract.mjs", "/src/diagnosis-view.mjs", "/src/dashboard.mjs"]);
const loginError = "E-mail ou senha inválidos para este acesso.";

const unavailable = {
  config: ["SIL-01", "A configuração do Supabase precisa ser revisada."],
  connection: ["SIL-02", "A Loja Silvia não conseguiu conectar ao Supabase."],
  redirect: ["SIL-05", "O endereço do Supabase redirecionou a conexão. Confira a URL do projeto."],
  timeout: ["SIL-06", "O Supabase demorou para responder. Tente novamente em instantes."],
  access: ["SIL-03", "Não foi possível conferir a lista de acesso no Supabase."],
  worker: ["SIL-04", "Acesso temporariamente indisponível."]
};

class AccessUnavailable extends Error {
  constructor(stage, upstreamStatus) {
    super(stage);
    this.stage = stage;
    this.upstreamStatus = upstreamStatus;
  }
}

function secure(response) {
  response.headers.set("Cache-Control", "private, no-store");
  response.headers.set("Referrer-Policy", "no-referrer");
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("X-Frame-Options", "DENY");
  return response;
}

function json(status, body, headers) {
  return secure(Response.json(body, { status, headers }));
}

function goToLogin() {
  return secure(new Response(null, { status: 303, headers: { Location: "/login" } }));
}

function cookie(token, seconds) {
  return `${cookieName}=${token}; Path=/; Max-Age=${seconds}; HttpOnly; Secure; SameSite=Strict`;
}

function accessToken(request) {
  const match = request.headers.get("Cookie")?.split(/;\s*/).find(value => value.startsWith(cookieName + "="));
  const token = match?.slice(cookieName.length + 1);
  return jwt.test(token ?? "") ? token : "";
}

async function readJson(request) {
  if (request.headers.get("Content-Type")?.split(";")[0] !== "application/json" || !request.body) return null;
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let size = 0;
  let text = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 4096) {
      await reader.cancel();
      return null;
    }
    text += decoder.decode(value, { stream: true });
  }
  try { return JSON.parse(text + decoder.decode()); } catch { return null; }
}

async function supabase(env, path, token, body, method = body === undefined ? "GET" : "POST") {
  const key = env.SUPABASE_PUBLISHABLE_KEY?.trim();
  let base;
  try {
    base = new URL(env.SUPABASE_URL?.trim());
  } catch {
    throw new AccessUnavailable("config");
  }
  if (base.protocol !== "https:" || base.username || base.password || !key?.startsWith("sb_publishable_")) {
    throw new AccessUnavailable("config");
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10000);
  let response;
  try {
    response = await fetch(new URL(path, base), {
      method,
      headers: {
        apikey: key,
        ...(token && { Authorization: `Bearer ${token}` }),
        ...(body !== undefined && { "Content-Type": "application/json" })
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      redirect: "manual",
      signal: controller.signal
    });
  } catch {
    throw new AccessUnavailable(controller.signal.aborted ? "timeout" : "connection");
  } finally {
    clearTimeout(timer);
  }
  if (response.status >= 300 && response.status < 400) {
    throw new AccessUnavailable("redirect", response.status);
  }
  return response;
}

async function accessLevel(env, token) {
  if (!token) return 0;
  const response = await supabase(env, "/rest/v1/rpc/silvia_store_access", token, {});
  if ([401, 403].includes(response.status)) return 0;
  if (!response.ok) throw new AccessUnavailable("access", response.status);
  const access = await response.json().catch(() => null);
  if (![0, 1, 2].includes(access)) throw new AccessUnavailable("access", response.status);
  return access;
}

async function totpFactors(env, token) {
  const response = await supabase(env, "/auth/v1/user", token);
  if (!response.ok) throw new AccessUnavailable("connection", response.status);
  const { factors } = await response.json();
  if (factors == null) return [];
  return factors.filter(factor => factor.factor_type === "totp" && uuid.test(factor.id));
}

async function serveAsset(env, request, path) {
  const target = new URL(path, request.url);
  const response = await env.ASSETS.fetch(new Request(target, { method: request.method }));
  return secure(new Response(response.body, { status: response.status, headers: response.headers }));
}

async function handleAuth(request, env, path) {
  const token = accessToken(request);
  if (path === "/api/auth/logout") {
    if (token) await supabase(env, "/auth/v1/logout?scope=local", token, {}).catch(() => {});
    return json(200, { signedOut: true }, { "Set-Cookie": cookie("", 0) });
  }
  const ip = request.headers.get("CF-Connecting-IP") || "local";
  const { success } = await env.AUTH_RATE_LIMIT.limit({ key: ip });
  if (!success) return json(429, { error: "Muitas tentativas. Aguarde um minuto." });

  const body = await readJson(request);
  if (!body || typeof body !== "object") return json(400, { error: "Dados de entrada inválidos." });

  if (path === "/api/auth/login") {
    const { email, password } = body;
    if (typeof email !== "string" || email.length > 254 || typeof password !== "string" || !password) {
      return json(400, { error: loginError });
    }
    const response = await supabase(env, "/auth/v1/token?grant_type=password", "", { email: email.trim(), password });
    if (!response.ok) {
      if (response.status === 429) return json(429, { error: "Muitas tentativas. Aguarde e tente novamente." });
      if (response.status === 401) throw new AccessUnavailable("config", response.status);
      if (response.status >= 500) throw new AccessUnavailable("connection", response.status);
      return json(401, { error: loginError });
    }
    const session = await response.json();
    if (!jwt.test(session.access_token ?? "") || await accessLevel(env, session.access_token) !== 1) {
      return json(401, { error: loginError });
    }
    const factors = await totpFactors(env, session.access_token);
    const factorId = factors.find(factor => factor.status === "verified")?.id ?? null;
    return json(200, { factorId }, { "Set-Cookie": cookie(session.access_token, 300) });
  }

  if (await accessLevel(env, token) !== 1) return json(401, { error: "Entre novamente para verificar o autenticador." });
  const factors = await totpFactors(env, token);
  const verified = factors.some(factor => factor.status === "verified");

  if (path === "/api/auth/enroll") {
    if (verified) return json(409, { error: "Já existe um autenticador. Entre novamente para usá-lo." });
    for (const factor of factors.filter(item => item.status === "unverified")) {
      const removal = await supabase(env, `/auth/v1/factors/${factor.id}`, token, undefined, "DELETE");
      if (!removal.ok) return json(502, { error: "Não foi possível reiniciar a configuração do autenticador." });
    }
    const response = await supabase(env, "/auth/v1/factors", token, { factor_type: "totp", friendly_name: "Loja Silvia" });
    if (!response.ok) return json(502, { error: "Não foi possível configurar o autenticador." });
    const factor = await response.json();
    if (!uuid.test(factor.id) || typeof factor.totp?.secret !== "string") throw new Error("Fator inválido.");
    const qrCode = typeof factor.totp.qr_code === "string" ? factor.totp.qr_code.trim() : "";
    // Supabase Auth returns an SVG document with an XML declaration and a generator comment.
    const svgDocument = /^(?:<\?xml[^?]*\?>\s*)?(?:<!--[\s\S]*?-->\s*)*<svg(?=[\s>])/;
    const qr = svgDocument.test(qrCode) ? "data:image/svg+xml;charset=utf-8," + encodeURIComponent(qrCode) :
      /^data:image\/svg\+xml[;,]/i.test(qrCode) ? qrCode : null;
    return json(200, { factorId: factor.id, secret: factor.totp.secret, qr });
  }

  const { factorId, code } = body;
  const allowed = typeof factorId === "string" && factors.some(factor =>
    factor.id === factorId && factor.status === (verified ? "verified" : "unverified"));
  if (!allowed || typeof code !== "string" || !/^\d{6}$/.test(code)) {
    return json(400, { error: "Digite o código de seis dígitos do autenticador." });
  }
  const endpoint = `/auth/v1/factors/${factorId}`;
  const challenge = await supabase(env, endpoint + "/challenge", token, {});
  if (!challenge.ok) return json(429, { error: "Aguarde e tente verificar novamente." });
  const { id } = await challenge.json();
  if (!uuid.test(id)) throw new Error("Desafio inválido.");
  const verification = await supabase(env, endpoint + "/verify", token, { challenge_id: id, code });
  if (!verification.ok) return json(401, { error: "Código inválido ou expirado. Tente novamente." });
  const session = await verification.json();
  if (!jwt.test(session.access_token ?? "") || await accessLevel(env, session.access_token) !== 2) {
    return json(403, { error: "Não foi possível confirmar o segundo fator." });
  }
  return json(200, { authenticated: true }, { "Set-Cookie": cookie(session.access_token, 3600) });
}

export default {
  async fetch(request, env) {
    const { pathname, origin } = new URL(request.url);
    const read = request.method === "GET" || request.method === "HEAD";
    const home = pathname === "/" || pathname === "/index.html";
    const api = pathname === "/api/gemini-summary" || authActions.has(pathname);

    try {
      if (read && pathname === "/login") return await serveAsset(env, request, "/login.html");
      if (read && publicAssets.has(pathname)) return await serveAsset(env, request, pathname);
      if (api && (request.method !== "POST" || request.headers.get("Origin") !== origin)) {
        return json(403, { error: "Abra a Loja Silvia para usar este recurso." });
      }
      if (authActions.has(pathname)) return await handleAuth(request, env, pathname);
      if ((!read || !(home || appAssets.has(pathname))) && !api) return json(404, { error: "Página não encontrada." });

      if (await accessLevel(env, accessToken(request)) !== 2) {
        return home ? goToLogin() : json(401, { error: "Entre com o autenticador para continuar." });
      }
      if (api) {
        const data = await readJson(request);
        const { status, body } = await generateSummary(data, env.GEMINI_API_KEY);
        return json(status, body);
      }
      return await serveAsset(env, request, home ? "/index.html" : pathname);
    } catch (failure) {
      const stage = failure instanceof AccessUnavailable ? failure.stage : "worker";
      const [code, message] = unavailable[stage];
      console.warn("SilviaStore access unavailable", { code, upstreamStatus: failure instanceof AccessUnavailable ? failure.upstreamStatus : undefined });
      return json(503, { error: `${message} (${code})` });
    }
  }
};
