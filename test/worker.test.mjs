import assert from "node:assert/strict";
import { test } from "node:test";
import worker from "../worker/index.mjs";

const origin = "https://silvia-store.example.com";
const factor = "11111111-1111-1111-1111-111111111111";
const challenge = "22222222-2222-2222-2222-222222222222";
const weak = "header.first.signature";
const strong = "header.second.signature";

test("protege páginas, dados e Gemini com lista de acesso e MFA", async t => {
  let allowed = true;
  let attemptsAllowed = true;
  let verified = false;
  let enrolled = false;
  let geminiCalls = 0;
  let authorizationStatus = 200;
  let unreachable = false;
  let redirectAuth = false;

  const env = {
    SUPABASE_URL: "https://example.supabase.co",
    SUPABASE_PUBLISHABLE_KEY: "sb_publishable_mock",
    GEMINI_API_KEY: "mock-key",
    ASSETS: { fetch: async request => new Response(new URL(request.url).pathname) },
    AUTH_RATE_LIMIT: { limit: async () => ({ success: attemptsAllowed }) }
  };
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (unreachable) throw new TypeError("network failure");
    const path = new URL(url).pathname;
    const authorization = options.headers.Authorization;
    if (url.hostname === "generativelanguage.googleapis.com" || String(url).startsWith("https://generativelanguage.googleapis.com/")) {
      geminiCalls++;
      assert.equal(options.headers["x-goog-api-key"], "mock-key");
      return Response.json({ candidates: [{ content: { parts: [{ text: "Resumo simulado." }] } }] });
    }
    assert.equal(options.headers.apikey, "sb_publishable_mock");
    assert.equal(options.redirect, "manual");

    if (path === "/rest/v1/rpc/silvia_store_access") {
      if (authorizationStatus !== 200) return new Response(null, { status: authorizationStatus });
      const level = allowed ? authorization === "Bearer " + weak ? 1 : authorization === "Bearer " + strong && verified ? 2 : 0 : 0;
      return Response.json(level);
    }
    if (path === "/auth/v1/token") {
      if (redirectAuth) return Response.redirect("https://elsewhere.example", 307);
      return Response.json({ access_token: weak, refresh_token: "must-stay-server-side" });
    }
    if (path === "/auth/v1/user") return Response.json({ factors: enrolled ? [{ id: factor, factor_type: "totp",
      status: verified ? "verified" : "unverified" }] : [] });
    if (path === "/auth/v1/factors") {
      enrolled = true;
      return Response.json({ id: factor, totp: { secret: "EXAMPLEKEY", qr_code: "<svg></svg>" } });
    }
    if (path.endsWith("/challenge")) return Response.json({ id: challenge });
    if (path.endsWith("/verify")) {
      const body = JSON.parse(options.body);
      assert.equal(body.challenge_id, challenge);
      if (body.code !== "123456") return new Response(null, { status: 401 });
      verified = true;
      return Response.json({ access_token: strong });
    }
    if (path === "/auth/v1/logout") return new Response(null, { status: 204 });
    assert.fail("Rota sem mock: " + path);
  });

  function send(path, { body, token, site = origin } = {}) {
    const method = body === undefined ? "GET" : "POST";
    const headers = {
      ...(token && { Cookie: "__Host-silvia=" + token }),
      ...(body !== undefined && { Origin: site, "Content-Type": "application/json" })
    };
    return worker.fetch(new Request(origin + path, { method, headers, body: JSON.stringify(body) }), env);
  }

  const totals = { count: 2, gross: 3000, net: 2700, fee: 300, netCount: 2, feeCount: 2 };
  const credentials = { email: "loja@example.com", password: "mock-password" };

  await t.test("distingue configuração inválida, indisponibilidade e migração ausente", async () => {
    const login = () => send("/api/auth/login", { body: credentials });
    const expectUnavailable = async code => {
      const response = await login();
      assert.equal(response.status, 503);
      assert.equal(response.headers.get("Set-Cookie"), null);
      assert.match((await response.json()).error, new RegExp(code));
    };
    t.mock.method(console, "warn", () => {});
    env.SUPABASE_URL = "example.supabase.co";
    await expectUnavailable("SIL-01");
    env.SUPABASE_URL = " https://example.supabase.co ";
    env.SUPABASE_PUBLISHABLE_KEY = " sb_publishable_mock ";
    unreachable = true;
    await expectUnavailable("SIL-02");
    unreachable = false;
    redirectAuth = true;
    await expectUnavailable("SIL-05");
    redirectAuth = false;
    authorizationStatus = 404;
    await expectUnavailable("SIL-03");
    authorizationStatus = 200;
  });

  await t.test("visita sem sessão só carrega a tela de login", async () => {
    const home = await send("/");
    assert.equal(home.status, 303);
    assert.equal(home.headers.get("Location"), "/login");
    assert.equal(await (await send("/login")).text(), "/login.html");
    assert.equal((await send("/src/sales.js")).status, 401);
    assert.equal((await send("/.env")).status, 404);
    assert.equal((await send("/server.mjs")).status, 404);
    assert.equal((await send("/api/gemini-summary", { body: totals })).status, 401);
  });

  await t.test("bloqueia origens externas, excesso de tentativas e contas fora da lista", async () => {
    assert.equal((await send("/api/auth/login", { body: credentials, site: "https://external.example" })).status, 403);
    attemptsAllowed = false;
    assert.equal((await send("/api/auth/login", { body: credentials })).status, 429);
    attemptsAllowed = true;
    allowed = false;
    const denied = await send("/api/auth/login", { body: credentials });
    assert.equal(denied.status, 401);
    assert.equal(denied.headers.get("Set-Cookie"), null);
    allowed = true;
  });

  await t.test("senha só libera etapa de MFA e token permanece no cookie", async () => {
    const pending = await send("/api/auth/login", { body: credentials });
    assert.deepEqual(await pending.json(), { factorId: null });
    assert.match(pending.headers.get("Set-Cookie"), /Max-Age=300; HttpOnly; Secure; SameSite=Strict/);
    assert.equal((await send("/", { token: weak })).status, 303);
    assert.equal((await send("/api/gemini-summary", { body: totals, token: weak })).status, 401);
    const enroll = await send("/api/auth/enroll", { body: {}, token: weak });
    assert.match((await enroll.json()).qr, /^data:image\/svg\+xml;/);
    assert.equal((await send("/api/auth/verify", { body: { factorId: factor, code: "000000" }, token: weak })).status, 401);
    const approval = await send("/api/auth/verify", { body: { factorId: factor, code: "123456" }, token: weak });
    assert.deepEqual(await approval.json(), { authenticated: true });
    assert.match(approval.headers.get("Set-Cookie"), /Max-Age=3600; HttpOnly; Secure; SameSite=Strict/);
  });

  await t.test("sessão AAL2 abre a home e revogação bloqueia os recursos", async () => {
    const home = await send("/", { token: strong });
    assert.equal(await home.text(), "/index.html");
    assert.equal(home.headers.get("Cache-Control"), "private, no-store");
    assert.equal(geminiCalls, 0);
    const summary = await send("/api/gemini-summary", { body: totals, token: strong });
    assert.deepEqual(await summary.json(), { summary: "Resumo simulado." });
    assert.equal((await send("/api/gemini-summary", { body: totals, token: strong, site: "https://external.example" })).status, 403);
    const logout = await send("/api/auth/logout", { body: {}, token: strong });
    assert.match(logout.headers.get("Set-Cookie"), /Max-Age=0/);
    allowed = false;
    assert.equal((await send("/", { token: strong })).status, 303);
    assert.equal((await send("/api/gemini-summary", { body: totals, token: strong })).status, 401);
    assert.equal(geminiCalls, 1);
  });
});
