import { todaySP, isoDay } from "./src/metrics.mjs";
import { store } from "./src/bi-store.mjs";
import { bars, panel as chartPanel, replaceRankPanels, replaceTrend, timeChart } from "./src/bi-ui.mjs";

const $ = id => document.getElementById(id);
const output = document.createElement("pre");
output.id = "motion-check-result";
output.hidden = true;
document.body.append(output);
const notes = [];
const check = (condition, label) => {
  notes.push((condition ? "PASS " : "FAIL ") + label);
  output.textContent = notes.join(" | ");
};
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
async function waitFor(condition) {
  for (let i = 0; i < 50 && !condition(); i++) await wait(30);
}
const change = node => node.dispatchEvent(new Event("change", { bubbles: true }));
async function go(hash) {
  location.hash = hash;
  await wait(75);
}
function fakeFile(text, name) {
  const input = $("bi-file");
  const bytes = new TextEncoder().encode(text);
  Object.defineProperty(input, "files", { configurable: true, value: [{
    name, size: bytes.byteLength, arrayBuffer: async () => bytes.buffer
  }] });
  change(input);
}
try {
  const mobile = matchMedia("(max-width: 760px)").matches;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  check(!!document.querySelector(".nav-indicator"), "indicador inicial");
  if (mobile) {
    $("nav-toggle").click();
    check(!$("primary-nav").inert, "menu mobile abre");
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    check($("primary-nav").inert && document.activeElement === $("nav-toggle"), "Escape fecha menu e devolve foco");
    $("nav-toggle").click();
    document.querySelector(".nav-backdrop").click();
    check($("primary-nav").inert, "backdrop fecha menu");
  } else {
      const anchors = [document.querySelector(".brand-mark"), $("nav-toggle").querySelector(".icon"),
        document.querySelector(".nav-link > .icon")];
      const starts = anchors.map(element => element.getBoundingClientRect().left);
      const aligned = () => anchors.every((element, index) => element.getBoundingClientRect().left === starts[index]);
    $("nav-toggle").click();
      check(document.querySelector(".app-shell").classList.contains("nav-compact") && aligned(), "sidebar compacta sem deslocar ícones");
      await wait(100);
      check(aligned(), "sidebar preserva alinhamento durante a transição");
    $("nav-toggle").click();
      check(!document.querySelector(".app-shell").classList.contains("nav-compact") && aligned(), "sidebar reverte com alinhamento");
  }
  await go("dados");
  check(!$("data-view").hidden && document.activeElement?.tagName === "H1", "rota e foco");
  fakeFile("x".repeat(5000001), "invalido.csv");
  await wait(60);
  check(!$("import-status").querySelector(".motion-busy") && ($("import-status").classList.contains("error") ||
    $("import-info").classList.contains("error")), "arquivo inválido sinalizado");
  const now = isoDay(todaySP()).split("-").reverse().join("/");
  const recent = isoDay(todaySP()-5).split("-").reverse().join("/");
  const older = isoDay(todaySP()-20).split("-").reverse().join("/");
  const head = "Data da venda;Hora;Cupom;ID do item;Produto;Quantidade;Valor bruto;Desconto;Custo histórico total;Despesas variáveis do item;Status;Operação";
  const rows = Array.from({ length: 240 }, (_, i) =>
    [i % 3 === 0 ? now : i % 3 === 1 ? recent : older, "10:45", "C" + i, "I" + i, "Produto " + i % 10, 1, "25,00", "0", "5,00", "0", "Finalizado", "Venda"].join(";"));
  // Virtual browser time can expire before native Web Crypto tasks run. The unit suite exercises hashing.
  const digest = crypto.subtle.digest;
  crypto.subtle.digest = async () => new Uint8Array(32).fill(23).buffer;
  fakeFile([head, ...rows].join("\n"), "amostra.csv");
  await waitFor(() => !$("import-preview").hidden && !$("import-confirm").disabled);
  crypto.subtle.digest = digest;
  check(!$("import-preview").hidden && !$("import-confirm").disabled, "arquivo válido gera prévia");
  const mappingSelect = $("import-mapping").querySelector("select");
  check(mappingSelect?.classList.contains("silvia-select") && !!mappingSelect.labels.length &&
    mappingSelect.options.length > 1, "mapeamento dinâmico mantém opções e rótulo no select personalizado");
  $("import-confirm").click();
  await waitFor(() => !!store.state.batches[0]);
  check(store.state.batches[0]?.size === 240, "lote persiste na sessão com 240 linhas");
  await go("inicio");
  const kpi = document.querySelector('#bi-kpis [data-metric="gross"]');
  check(!!kpi && !$("bi-report").hidden, "painel e KPIs com dados importados");
  const initialMetric = kpi?.querySelector(".motion-visually-hidden")?.textContent;
  const pick = $("bi-period");
  if (CSS.supports("appearance", "base-select") && CSS.supports("selector(::picker(select))")) {
    const picker = getComputedStyle(pick, "::picker(select)");
    const field = getComputedStyle(pick);
    const row = getComputedStyle(pick.options[1]);
    check(field.appearance === "base-select" && picker.boxShadow !== "none" &&
      row.backgroundImage.startsWith("linear-gradient") && row.backgroundSize.endsWith("1px"),
      "select aplica sombra e separadores às opções");
    check(field.borderTopLeftRadius === "14px" && picker.borderTopLeftRadius === "18px" &&
      field.paddingInlineStart === "12px" && row.paddingInlineStart === "12px" && row.minBlockSize === "44px",
      "select harmoniza raios, alinhamento e alvos de toque");
    check(field.alignItems === "center" && picker.justifySelf === "anchor-center", "campo e menu centralizados");
    const directional = CSS.supports("container-type", "anchored") && !reduced;
    check(directional ?
      picker.transitionProperty.includes("--silvia-select-reveal") && picker.transitionProperty.includes("opacity") &&
        picker.overflow === "hidden" && picker.opacity === "0" :
      picker.clipPath === "none" && picker.overflow === "auto" && picker.opacity === "1",
    "select combina recorte direcional e opacidade e respeita o movimento reduzido");
    check(picker.scrollbarGutter === "auto", "select reserva espaço apenas quando a rolagem exige");
  }
  const option = [...pick.options].find(opt => opt.value === "today");
  if (option) {
    pick.value = "today"; change(pick);
    check(kpi === document.querySelector('#bi-kpis [data-metric="gross"]'), "KPI preserva o card no filtro");
    const exact = kpi?.querySelector(".motion-visually-hidden")?.textContent;
    const displayed = kpi?.querySelector('[aria-hidden="true"]')?.textContent;
    check(initialMetric !== exact && displayed === (reduced ? exact : initialMetric),
      "KPI separa interpolação visual do valor acessível imediato");
    pick.value = "imported"; change(pick);
    check(!pick.selectedOptions[0].disabled && $("bi-imported-range").textContent.includes(older) &&
      $("bi-range").textContent.includes(older), "período importado mostra as datas reais do lote");
  }
  const points = $("bi-trend").querySelectorAll(".point");
  points[0]?.focus();
  check($("bi-trend").querySelector(".bi-crosshair")?.getAttribute("visibility") === "visible", "crosshair acompanha foco");
  const chartFixture = document.createElement("div");
  $("overview-view").append(chartFixture);
  const date = todaySP();
  const chartRows = value => [0, value, 100].map((item, i) => ({
    current: { day: date + i, value: item }, previous: null
  }));
  const firstChart = timeChart(chartRows(25), "number", "day");
  replaceTrend(chartFixture, firstChart, "synthetic");
  const plot = firstChart.querySelector(".bi-plot");
  const middle = plot.querySelectorAll(".point")[1];
  const hoverAt = y => {
    const coordinates = new DOMPoint(Number(middle.getAttribute("cx")), y).matrixTransform(plot.getScreenCTM());
    plot.dispatchEvent(new PointerEvent("pointermove", { clientX: coordinates.x, clientY: coordinates.y }));
    return firstChart.querySelector(".bi-chart-note").textContent;
  };
  const upper = hoverAt(17), lower = hoverAt(213);
  check(upper === lower && upper.endsWith("25"), "gráfico consulta o mesmo valor em qualquer altura da coluna");
  const secondChart = timeChart(chartRows(60), "number", "day");
  const pointsFinal = secondChart.querySelector(".series").getAttribute("points");
  const areaFinal = secondChart.querySelector(".area").getAttribute("points");
  replaceTrend(chartFixture, secondChart, "synthetic");
  const inMotion = secondChart.querySelector(".series").getAttribute("points") !== pointsFinal &&
    secondChart.querySelector(".area").getAttribute("points") !== areaFinal;
  check(inMotion === !reduced, "linha e área interpolam apenas com movimento ativo");
  replaceTrend(chartFixture, timeChart(chartRows(60), "money", "day"), "synthetic-money");
  chartFixture.replaceChildren(chartPanel("Ranking", bars([{ key: "a", label: "A", value: 15 },
    { key: "b", label: "B", value: 10 }], "number")));
  replaceRankPanels(chartFixture, chartPanel("Ranking", bars([{ key: "b", label: "B", value: 20 },
    { key: "a", label: "A", value: 15 }], "number")));
  const ranking = chartFixture.querySelector(".bi-bars");
  const rankMotion = ranking.querySelector("li").getAnimations({ subtree: true }).length > 0;
  check(ranking.firstElementChild.textContent.startsWith("B20") && rankMotion === !reduced,
    "ranking mantém identidade e valores atualizados");
  chartFixture.remove();
  const summary = $("bi-profit").parentElement.querySelector("summary");
  const panel = summary.parentElement;
  const fullWidth = panel.getBoundingClientRect().width;
  const closedHeight = panel.getBoundingClientRect().height;
  summary.click();
  if (!reduced) {
    const animation = panel.getAnimations().find(item => item.effect.getKeyframes().some(frame => "height" in frame));
    check(!!animation, "expansão anima a altura real");
    if (animation) animation.currentTime = 90;
  }
  summary.click();
  summary.click();
  for (const animation of panel.getAnimations()) animation.finish();
  await wait(30);
  check(panel.open && !panel.classList.contains("motion-fold-running"), "inversão rápida assenta aberto");
  summary.click();
  for (const animation of panel.getAnimations()) animation.finish();
  await wait(30);
  check(!panel.open && panel.getBoundingClientRect().width === fullWidth && panel.getBoundingClientRect().height === closedHeight && !panel.classList.contains("motion-fold-running"),
    "recolhimento conclui sem alterar largura");
  if (reduced) check(panel.getAnimations().length === 0, "movimento reduzido sem animação de altura");
    const priorTheme = document.documentElement.dataset.theme;
    await go("configuracoes");
    const themeToggle = $("theme-toggle");
    check(!themeToggle.closest("[hidden]") && themeToggle.closest("#settings-view") && !$("primary-nav").contains(themeToggle),
      "tema acessível em Configurações");
    themeToggle.click();
    check(document.documentElement.dataset.theme !== priorTheme &&
      localStorage.getItem("silvia-theme") === document.documentElement.dataset.theme, "tema alterna e persiste");
    themeToggle.click();
    await go("inicio");

  const abortingFetch = (_url, { signal }) => new Promise((_resolve, reject) =>
    signal.addEventListener("abort", () => reject(new DOMException("Abort", "AbortError")), { once: true }));
  window.fetch = abortingFetch;
  $("gemini-generate").click();
  check(!$("gemini-cancel").hidden && !!$("gemini-status").querySelector(".motion-busy"), "Gemini em processamento");
  $("gemini-cancel").click();
  check($("gemini-cancel").hidden && !$("gemini-status").querySelector(".motion-busy") &&
    document.activeElement === $("gemini-generate"), "Gemini cancela e devolve foco");
  window.fetch = async () => { throw new TypeError("network"); };
  $("gemini-generate").click();
  await wait(80);
  check($("gemini-cancel").hidden && /Falha de conexão/.test($("gemini-status").textContent), "Gemini trata falha de rede");
  window.scrollTo(0, 520);
  const previousScroll = window.scrollY;
  document.querySelector('[data-route="planejamento"]').click();
  await wait(75);
  history.back();
  await wait(110);
  check(!$("overview-view").hidden && Math.abs(window.scrollY - previousScroll) < 5, "histórico restaura rota e rolagem");
  output.dataset.done = "true";
  window.scrollTo(0, 0);
} catch (error) {
  output.textContent += " | EXCEPTION " + error.stack;
}
