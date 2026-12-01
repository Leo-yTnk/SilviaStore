import "./data-view.mjs";
import { reveal } from "./motion.mjs";
import { showGoals } from "./goals-view.mjs";
import { updateDiagnosis } from "./diagnosis-view.mjs";
import { formatDay } from "./csv.mjs";
import { abc, breakdown, comparePeriod, difference, groups, importedPeriod, isoDay, metrics, operatingDays, periodFor,
  receivableDays, receiptTrends, report, todaySP, trends } from "./metrics.mjs";
import { store } from "./bi-store.mjs";
import { $, bars, dateTime, el, empty, heatmap, kpi, panel, rangeText, replaceRankPanels, replaceTrend, table, timeChart, updateKpis, valueOf } from "./bi-ui.mjs";

const periodInput = $("bi-period");
const importedOption = periodInput.querySelector('[value="imported"]');
const today = todaySP();
$("bi-from").value = isoDay(today - 29);
$("bi-to").value = isoDay(today);
let trendManuallyChosen = false;
let current, previous;
let reportInputs;

function changeOf(key) {
  return difference(current.values[key], previous?.values[key] ?? null);
}

const unavailable = "Dados insuficientes para esta análise no período.";
function rank(rows, key, type, ordered = true, limit = 8) {
  if (!rows.length || rows.some(row => row[key] === null)) return empty(unavailable);
  const data = rows.map(row => ({ key: row.key, label: row.label, value: row[key] }));
  if (ordered) data.sort((a, b) => b.value - a.value);
  return bars(data.slice(0, limit), type, unavailable);
}

function metricGroup(keys) {
  const node = el("div", null, "bi-kpis bi-wide");
  for (const key of keys) node.append(kpi(key, current.values[key], previous ? previous.values[key] : undefined));
  return node;
}

function autoBucket(range) {
  const days = range.end - range.start + 1;
  return days <= 45 ? "day" : days <= 160 ? "week" : "month";
}

function renderTrend() {
  if (!current) return;
  const preset = $("bi-granularity").value;
  const days = current.range.end - current.range.start + 1;
  const bucket = preset === "auto" ? autoBucket(current.range) : preset;
  const metric = $("bi-trend-metric").value;
  $("bi-trend-caption").textContent = bucket === "day" && days > 366 ?
    "Intervalo maior que 366 dias. Agrupe por semana ou mês." :
    "Valores importados. As lacunas indicam datas sem registros válidos.";
  replaceTrend($("bi-trend"), bucket === "day" && days > 366 ? empty("Selecione um agrupamento mais amplo.") :
    timeChart(trends(current, previous, metric, bucket), metrics[metric][1], bucket), metric);
}

function showCommercial(views, keys) {
  const products = views.labeled ? views.products : [];
  const movement = el("div", null, "bi-stack");
  if (views.heat.length) {
    const counts = views.hours.filter(row => row.value > 0).sort((a, b) => b.value - a.value);
    if (counts.length) movement.append(el("p", "Pico observado às " + counts[0].label + " (" + counts[0].value +
      " cupons). Menor volume entre horários com venda às " + counts.at(-1).label + " (" + counts.at(-1).value + ").", "muted"));
  }
  movement.append(heatmap(views.heat));
  const dimensions = el("details", null, "panel bi-wide bi-fold");
  const charts = el("div", null, "bi-grid");
  charts.append(panel("Cupons por faixa de valor", bars(views.couponValues, "number", unavailable)),
    panel("Cupons por dia da semana", bars(views.days, "number", unavailable)),
    panel("Vendas por horário", rank(views.hours.filter(row => row.value > 0), "value", "number", false, 24)),
    panel("Movimento por dia e horário", movement, true));
  dimensions.append(el("summary", "Distribuição dos cupons e horários de movimento"), charts);
  dimensions.open = $("bi-commercial").querySelector("details")?.open ?? false;
  replaceRankPanels($("bi-commercial"), metricGroup(keys),
    panel("Mais vendidos por quantidade", rank(products, "units", "number")),
    panel("Produtos por faturamento", rank(products, "revenue", "money")),
    panel("Faturamento por categoria", rank(views.categories, "revenue", "money"), true),
    dimensions
  );
}

function showFinance(views, paymentDays) {
  const receipts = table(["Data de liberação", "Previsto", "Confirmado", "Diferença"], paymentDays.map(row => [
    formatDay(row.day), valueOf(row.expected, "money"), valueOf(row.confirmed, "money"), valueOf(row.gap, "money")
  ]), "Importe datas e valores de liberação ou um extrato de recebimentos.");
  const schedule = el("div", null, "bi-stack");
  const bucket = autoBucket(current.range);
  schedule.append(timeChart(receiptTrends(paymentDays, current.range, bucket), "money", bucket, ["Previsto", "Confirmado"]),
    el("p", "A evolução considera os valores disponíveis. Na tabela, a diferença exige previsão e confirmação para os mesmos grupos.", "muted"), receipts);
  replaceRankPanels($("bi-financial"),
    metricGroup(["paymentGross", "net", "fee", "feeRate"]),
    panel("Bruto por meio de pagamento", rank(views.byMethod, "value", "money")),
    panel("Taxas por operadora ou meio", rank(views.byFee, "value", "money")),
    panel("Calendário de recebimentos", schedule, true)
  );
  $("finance-period").textContent = rangeText(current.range) + " · Por data de liberação ou depósito";
  $("finance-detail").replaceChildren(table(["Data", "Previsto", "Confirmado", "Diferença"], paymentDays.map(row => [
    formatDay(row.day), valueOf(row.expected, "money"), valueOf(row.confirmed, "money"), valueOf(row.gap, "money")
  ]), "Nenhum recebimento com data no período selecionado."));
}

function showProfit(views) {
  const products = views.labeled ? views.products : [];
  const abcView = key => table(["Produto", "Valor", "Participação acumulada", "Classe"],
    abc(products, key).map(row => [row.label, valueOf(row.value, "money"), valueOf(row.cumulative, "percent"), row.grade]),
    "Dados insuficientes ou saldo negativo por produto. A curva usa bases positivas completas.");
  const composition = ["revenue", "cmv", "profit", "contributionValue"].map(key => ({
    label: metrics[key][0], value: current.values[key]
  }));
  if (current.values.profit !== null && current.values.contributionValue !== null) composition.splice(2, 0, {
    label: "Despesas variáveis", value: current.values.profit - current.values.contributionValue
  });
  replaceRankPanels($("bi-profit"),
    ...["profit", "productivity"].map(group => {
      const node = metricGroup(Object.keys(metrics).filter(key => metrics[key][2] === group));
      const title = el("h3", groups[group], "bi-wide");
      node.prepend(title);
      return node;
    }),
    panel("Margem bruta por categoria", rank(views.categories, "margin", "percent")),
    panel("Produtos por lucro bruto", rank(products, "profit", "money")),
    panel("Receitas, custos e despesas", current.values.revenue === null ? empty(unavailable) : bars(composition, "money", unavailable), true),
    panel("Curva ABC de faturamento", abcView("revenue"), true),
    panel("Curva ABC de contribuição", abcView("contributionValue"), true)
  );
}

function showAlerts(views, paymentDays, goal) {
  const alerts = [];
  const captures = [
    ["revenue", -.10, "Queda no faturamento", "Compare estoque, volume de cupons e produtos que perderam vendas."],
    ["ticket", -.05, "Ticket médio menor", "Confira a combinação de itens, faixas de preço e descontos."],
    ["feeRate", .10, "Taxa média maior", "Compare a composição dos meios e as taxas contratadas."]
  ];
  for (const [key, threshold, title, action] of captures) {
    const delta = changeOf(key);
    if (!delta || delta.relative === null || (threshold < 0 ? delta.relative > threshold : delta.relative < threshold)) continue;
    alerts.push({ title, evidence: valueOf(delta.relative, "percent") + " frente ao comparativo selecionado.", action,
      priority: Math.abs(delta.relative) >= .2 ? "Alta" : "Média" });
  }
  const discrepancies = paymentDays.filter(row => row.gap !== null && row.gap !== 0);
  if (discrepancies.length) alerts.push({ title: "Diferenças a conferir", evidence: discrepancies.length +
    " dia(s) com diferença. Soma das diferenças em valor absoluto: " +
    valueOf(discrepancies.reduce((sum, row) => sum + Math.abs(row.gap), 0), "money") + ".",
    priority: "Alta", action: "Confira as datas de depósito e os ajustes no extrato da operadora." });
  if (views.labeled && views.products.length > 1 && views.products.every(row => row.revenue !== null && row.revenue >= 0)) {
    const total = views.products.reduce((sum, row) => sum + row.revenue, 0);
    const top = views.products.reduce((highest, row) => row.revenue > highest.revenue ? row : highest);
    if (total > 0 && top.revenue / total >= .35) alerts.push({ title: "Faturamento concentrado", evidence: top.label + " responde por " +
      valueOf(top.revenue / total, "percent") + " do faturamento líquido por produto.", priority: "Média",
      action: "Acompanhe a disponibilidade desse produto e teste alternativas de venda." });
  }
  if (goal.projection && goal.target !== null && goal.projection.value < goal.target) alerts.push({
    title: "Meta de faturamento em risco", evidence: "Estimativa de " + valueOf(goal.projection.value, "money") + " ante meta de " + valueOf(goal.target, "money") + ".",
    priority: "Média", action: "Calcule o volume adicional necessário por dia de operação."
  });
  if (current.low.length) alerts.push({ title: "Produtos no estoque mínimo", evidence: current.low.length +
    " SKU(s) no limite ou abaixo dele, nas últimas posições importadas até o fim do período.",
    priority: "Alta", action: "Confira o saldo físico antes de programar novas compras." });
  const list = el("ul", null, "bi-alerts");
  for (const alert of alerts) {
    const row = el("li");
    row.append(el("small", "Prioridade " + alert.priority.toLowerCase()), el("strong", alert.title),
      el("p", alert.evidence, "muted"), el("p", alert.action, "muted"));
    list.append(row);
  }
  $("bi-alerts").replaceChildren(alerts.length ? list : empty("Nenhum alerta acionado pelos dados disponíveis nesta seleção."));
}

function refresh() {
  const dated = todaySP();
  const custom = periodInput.value === "custom";
  for (const node of document.querySelectorAll("[data-custom]")) node.hidden = !custom;
  const data = store.data();
  const coverage = importedPeriod(data);
  importedOption.disabled = !coverage;
  $("bi-imported-range").textContent = coverage ?
    "Dados importados · " + rangeText(coverage) : "Nenhum registro importado com data.";
  const range = periodInput.value === "imported" ? coverage :
    periodFor(periodInput.value, dated, $("bi-from").value, $("bi-to").value);
  const active = store.state.batches.filter(batch => !batch.reversed);
  const last = active.at(-1);
  $("bi-update").textContent = last ? "Última importação ativa · " + dateTime(last.created) : "Nenhuma importação confirmada";
  const wasEmpty = $("bi-report").hidden;
  $("bi-empty").hidden = !!last;
  $("bi-report").hidden = !range || !last;
  if (!range) {
    current = null;
    reportInputs = null;
    $("bi-range").textContent = periodInput.value === "imported" ?
      "Importe registros com data para usar este período." : "Informe um intervalo válido de até dez anos.";
    $("finance-detail").replaceChildren(empty("Selecione um período válido na Visão geral."));
    $("finance-period").textContent = "";
    updateDiagnosis(null);
    return;
  }
  const comparison = comparePeriod(range, $("bi-comparison").value);
  $("bi-range").textContent = rangeText(range) + (comparison ? " · Comparativo " + rangeText(comparison) : "") + " · Horário de Brasília";
  const weekdays = store.state.weekdays;
  const selection = JSON.stringify([dated, range, comparison]);
  const sameReport = reportInputs?.selection === selection && reportInputs.batches === store.state.batches &&
    reportInputs.weekdays === weekdays;
  if (sameReport && reportInputs.goals === store.state.goals) return;
  reportInputs = { selection, batches: store.state.batches, weekdays, goals: store.state.goals };
  if (sameReport) {
    const goal = showGoals(range, data, dated);
    showAlerts(breakdown(current), receivableDays(data, range), goal);
    return;
  }
  const elapsedDays = selected => operatingDays({ start: selected.start, end: Math.min(selected.end, dated) }, weekdays);
  current = report(data, range, elapsedDays(range));
  previous = comparison ? report(data, comparison, elapsedDays(comparison)) : null;
  const trendMetric = $("bi-trend-metric");
  if (!trendManuallyChosen) trendMetric.value = current.values.gross === null && current.values.paymentGross !== null ? "paymentGross" : "gross";
  const primary = ["gross", "revenue", "coupons", "ticket"];
  if (!current.items.length && current.values.paymentGross !== null) primary[0] = "paymentGross";
  updateKpis($("bi-kpis"), primary, current.values, previous?.values);
  renderTrend();
  const views = breakdown(current);
  const paymentDays = receivableDays(data, range);
  showCommercial(views, ["discounts", "discountRate"]);
  showFinance(views, paymentDays);
  showProfit(views);
  const goal = showGoals(range, data, dated);
  showAlerts(views, paymentDays, goal);
  updateDiagnosis({ current, previous });
  if (wasEmpty && !$("bi-report").hidden) reveal($("bi-kpis"));
}

for (const id of ["bi-period", "bi-comparison", "bi-from", "bi-to"]) $(id).addEventListener("change", refresh);
$("bi-trend-metric").addEventListener("change", () => { trendManuallyChosen = true; renderTrend(); });
$("bi-granularity").addEventListener("change", renderTrend);
document.addEventListener("bi-updated", refresh);
matchMedia("(max-width: 540px)").addEventListener("change", renderTrend);
refresh();
