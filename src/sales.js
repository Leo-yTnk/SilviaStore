"use strict";

const $ = id => document.getElementById(id);
const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const format = cents => cents === null ? "—" : money.format(cents / 100);
const collator = new Intl.Collator("pt-BR", { numeric: true });
const sortLabels = (a, b) => collator.compare(a.label, b.label);
const normalize = value => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase();
const label = value => value.trim().replace(/\s+/g, " ");
const dayMs = 86400000;
const dayFormat = new Intl.DateTimeFormat("pt-BR", {timeZone: "UTC", day: "2-digit", month: "2-digit", year: "numeric"});
const formatDay = day => dayFormat.format(day * dayMs);
const methods = new Map();
const rules = new Map();
const dailyReceipts = new Map();
let sales = [];
let loadVersion = 0;

function parseCSV(text, separator) {
  const rows = [];
  let row = [], field = "", quoted = false, closed = false;
  function finishField() {
    row.push(field);
    field = "";
    closed = false;
  }
  function finishRow() {
    finishField();
    if (row.some(value => value.trim())) rows.push(row);
    row = [];
  }
  for (let index = 0; index < text.length; index++) {
    const char = text[index];
    if (quoted) {
      if (char !== '"') field += char;
      else if (text[index + 1] === '"') { field += '"'; index++; }
      else { quoted = false; closed = true; }
    } else if (char === separator) {
      finishField();
    } else if (char === "\n" || char === "\r") {
      finishRow();
      if (char === "\r" && text[index + 1] === "\n") index++;
    } else if (closed) {
      if (char !== " " && char !== "\t") throw new Error("Há aspas fora do padrão no CSV.");
    } else if (char === '"' && !field.trim()) {
      field = "";
      quoted = true;
    } else {
      field += char;
    }
  }
  if (quoted) throw new Error("Há um campo com aspas sem fechamento no CSV.");
  finishRow();
  return rows;
}

const columns = {
  method: ["forma de pagamento", "meio de pagamento", "metodo de pagamento"],
  gross: ["valor bruto", "total bruto", "valor da venda"],
  fee: ["valor taxa", "valor da taxa", "taxa cobrada"],
  net: ["valor liquido", "total liquido"],
  saleDate: ["data da transacao", "data da venda"],
  release: ["data prevista de liberacao", "data prevista de recebimento"],
  canceled: ["data do cancelamento", "data de cancelamento"],
  brand: ["bandeira"],
  installment: ["parcela", "parcelamento", "parcelas"],
  status: ["status", "situacao"]
};

function readTable(text) {
  const firstLine = text.split(/\r?\n/, 1)[0];
  for (const separator of [";", ",", "\t"]) {
    let header;
    try {
      header = (parseCSV(firstLine, separator)[0] || []).map(normalize);
    } catch {
      continue;
    }
    const indices = Object.fromEntries(Object.entries(columns).map(([key, aliases]) =>
      [key, header.findIndex(value => aliases.includes(value))]));
    if (indices.method >= 0 && indices.gross >= 0) {
      return { rows: parseCSV(text, separator).slice(1), indices, width: header.length };
    }
  }
  throw new Error("O CSV precisa ter as colunas Forma de Pagamento e Valor Bruto no cabeçalho.");
}

function cents(raw) {
  let value = raw.trim().replace(/^R\$\s*/i, "").trim();
  if (/^-?\d{1,3}(\.\d{3})+(,\d{1,2})?$/.test(value)) value = value.replace(/\./g, "");
  if (!/^-?\d+(?:[.,]\d{1,2})?$/.test(value)) return null;
  const [whole, decimal = ""] = value.replace(/^-/, "").split(/[.,]/);
  const result = (Number(whole) * 100 + Number(decimal.padEnd(2, "0"))) * (value.startsWith("-") ? -1 : 1);
  return Number.isSafeInteger(result) ? result : null;
}

function calendarDay(raw) {
  const value = raw.trim();
  const brazil = /^(\d{2})\/(\d{2})\/(\d{4})(?=$|[ T])/.exec(value);
  const iso = /^(\d{4})-(\d{2})-(\d{2})(?=$|[ T])/.exec(value);
  if (!brazil && !iso) return null;
  const [year, month, day] = (brazil ? [brazil[3], brazil[2], brazil[1]] : iso.slice(1)).map(Number);
  const time = Date.UTC(year, month - 1, day);
  return new Date(time).getUTCDate() === day && new Date(time).getUTCMonth() === month - 1 ? time / dayMs : null;
}

function importSales(text) {
  const { rows, indices, width } = readTable(text.replace(/^\uFEFF/, ""));
  const approved = new Set(["aprovada", "aprovado", "approved", "paga", "pago", "paid", "confirmada", "confirmado", "concluida", "concluido", "liquidada", "liquidado", "recebida", "recebido"]);
  let excluded = 0, invalid = 0;
  const accepted = [];
  for (const row of rows) {
    if (row.length !== width) { invalid++; continue; }
    const get = key => row[indices[key]] || "";
    if (get("canceled").trim().replace(/^[-–—]+$/, "") || (indices.status >= 0 && !approved.has(normalize(get("status"))))) {
      excluded++;
      continue;
    }
    const gross = cents(get("gross"));
    const method = label(get("method"));
    if (gross === null || gross < 0 || !method) { invalid++; continue; }
    const brand = label(get("brand"));
    const installment = label(get("installment"));
    const methodKey = normalize(method);
    const ruleKey = JSON.stringify([methodKey, normalize(brand), normalize(installment)]);
    accepted.push({
      method, brand, installment, methodKey, ruleKey, gross, fee: cents(get("fee")), net: cents(get("net")),
      date: calendarDay(get("saleDate")), release: calendarDay(get("release"))
    });
  }
  return { accepted, invalid, excluded, noStatus: indices.status < 0 };
}

function notice(message, error = false) {
  $("notice").textContent = message;
  $("notice").classList.toggle("error", error);
  $("notice").hidden = !message;
}

function applyImport(result, demo = false) {
  $("demo-flag").hidden = !demo;
  methods.clear();
  rules.clear();
  dailyReceipts.clear();
  sales = result.accepted;
  for (const sale of sales) {
    if (!methods.has(sale.methodKey)) {
      methods.set(sale.methodKey, { key: sale.methodKey, label: sale.method, enabled: true, received: "" });
    }
    if (!rules.has(sale.ruleKey)) {
      rules.set(sale.ruleKey, { label: sale.method, brand: sale.brand, installment: sale.installment, rate: null, fixed: 0, days: null });
    }
  }
  $("source").value = "report";
  $("extra-receipt").reset();
  extraNotice("");
  let firstDate = Infinity, lastDate = -Infinity;
  for (const sale of sales) {
    if (sale.date === null) continue;
    firstDate = Math.min(firstDate, sale.date);
    lastDate = Math.max(lastDate, sale.date);
  }
  $("period").textContent = firstDate === Infinity ? "Acompanhe vendas e recebimentos." :
    "Vendas de " + formatDay(firstDate) + (firstDate === lastDate ? "" : " a " + formatDay(lastDate));
  renderControls();
  refreshFigures();
  $("dashboard").hidden = !sales.length;
  $("sections").hidden = !sales.length;
  $("start").hidden = !!sales.length;
  $("clear").hidden = false;
  const messages = [sales.length ? sales.length + " venda(s) incluída(s)." : "Nenhuma venda pôde ser incluída."];
  if (result.excluded) messages.push(result.excluded + " linha(s) com cancelamento ou sem status de aprovação reconhecido.");
  if (result.invalid) messages.push(result.invalid + " linha(s) com formato, meio ou valor bruto inválido.");
  if (result.noStatus && !demo) messages.push("CSV sem coluna Status. Confira se ele contém apenas vendas confirmadas.");
  notice(messages.join(" "), !sales.length);
  document.dispatchEvent(new Event("sales-report-changed"));
}

function cell(row, value, numeric = false, heading = false) {
  const element = document.createElement(heading ? "th" : "td");
  if (heading) element.scope = "row";
  if (numeric) element.className = "num";
  if (value instanceof Node) element.append(value);
  else element.textContent = value;
  row.append(element);
  return element;
}

function emptyRow(parent, width, message) {
  const row = document.createElement("tr");
  const column = cell(row, message);
  column.colSpan = width;
  column.className = "empty";
  parent.replaceChildren(row);
}

function inputNumber(name, initial, parse, onChange, placeholder = "—", mode = "decimal") {
  const input = document.createElement("input");
  input.type = "text";
  input.inputMode = mode;
  input.autocomplete = "off";
  input.spellcheck = false;
  input.placeholder = placeholder;
  input.value = initial;
  input.setAttribute("aria-label", name);
  input.addEventListener("input", () => {
    const value = input.value.trim();
    const parsed = value ? parse(value) : null;
    const invalid = !!value && parsed === null;
    input.classList.toggle("invalid", invalid);
    input.setAttribute("aria-invalid", String(invalid));
    input.title = invalid ? "Confira o formato e informe um valor válido." : "";
    onChange(parsed, input.value, invalid);
  });
  return input;
}

function parseRate(value) {
  if (!/^\d+(?:[.,]\d{1,4})?$/.test(value)) return null;
  const [whole, fraction = ""] = value.replace(",", ".").split(".");
  const units = Number(whole) * 10000 + Number(fraction.padEnd(4, "0"));
  return units <= 1000000 ? units : null;
}

function parseDays(value) {
  return /^\d+$/.test(value) && Number(value) <= 36500 ? Number(value) : null;
}

function positiveMoney(value) {
  const amount = cents(value);
  return amount !== null && amount >= 0 ? amount : null;
}

function renderControls() {
  const filters = $("filters");
  filters.querySelectorAll("label").forEach(item => item.remove());
  const options = document.createDocumentFragment();
  for (const method of [...methods.values()].sort(sortLabels)) {
    const option = document.createElement("option");
    option.value = method.key;
    option.textContent = method.label;
    options.append(option);
    const item = document.createElement("label");
    item.className = "chip";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = method.enabled;
    input.addEventListener("change", () => {
      method.enabled = input.checked;
      refreshFigures();
    });
    item.append(input, method.label);
    filters.append(item);
  }
  $("extra-method").replaceChildren(options);
  const fragment = document.createDocumentFragment();
  for (const rule of [...rules.values()].sort((a, b) => sortLabels(a, b) ||
    collator.compare(a.brand, b.brand) || collator.compare(a.installment, b.installment))) {
    const row = document.createElement("tr");
    cell(row, rule.label, false, true);
    cell(row, rule.brand || "—");
    cell(row, rule.installment || "—");
    const name = [rule.label, rule.brand, rule.installment].filter(Boolean).join(" · ");
    cell(row, inputNumber("Taxa de " + name, "", parseRate, value => {
      rule.rate = value;
      refreshFigures();
    }));
    cell(row, inputNumber("Tarifa fixa de " + name, "", positiveMoney, (value, raw, invalid) => {
      rule.fixed = invalid ? null : (value ?? 0);
      refreshFigures();
    }, "0,00"));
    cell(row, inputNumber("Prazo de " + name, "", parseDays, value => {
      rule.days = value;
      renderSchedule();
    }, "—", "numeric"));
    fragment.append(row);
  }
  $("rules").replaceChildren(fragment);
}

function estimatedNet(sale) {
  const { rate, fixed } = rules.get(sale.ruleKey);
  if (rate === null || fixed === null) return null;
  const fee = Number((BigInt(sale.gross) * BigInt(rate) + 500000n) / 1000000n);
  return sale.gross - fee - fixed;
}

function summarize(items) {
  const totals = { gross: 0, fee: 0, net: 0, estimate: 0, feeCount: 0, netCount: 0, estimateCount: 0 };
  for (const sale of items) {
    totals.gross += sale.gross;
    for (const [key, value] of [["fee", sale.fee], ["net", sale.net], ["estimate", estimatedNet(sale)]]) {
      if (value === null) continue;
      totals[key] += value;
      totals[key + "Count"]++;
    }
  }
  return totals;
}

function activeSales() {
  return sales.filter(sale => methods.get(sale.methodKey).enabled);
}

function writeTotal(element, amount, covered, count) {
  const partial = covered > 0 && covered < count;
  element.textContent = covered ? format(amount) + (partial ? " *" : "") : "—";
  element.title = covered < count ? covered + " de " + count + " vendas com valor" : "";
}

function writeDelta(received, net, target) {
  const delta = received === null || net === null ? null : received - net;
  target.textContent = delta === null ? "—" : (delta > 0 ? "+" : "") + format(delta);
  target.classList.toggle("difference", delta !== null && delta !== 0);
  target.classList.toggle("match", delta === 0);
}

function writeDifference(method, net, target) {
  writeDelta(positiveMoney(method.received), net, target);
}

function refreshFigures() {
  const filtered = activeSales();
  const totals = summarize(filtered);
  $("gross").textContent = format(totals.gross);
  $("count").textContent = filtered.length + " venda(s) selecionada(s)";
  for (const [id, key] of [["fees", "fee"], ["net", "net"], ["estimate", "estimate"]]) {
    const covered = totals[key + "Count"];
    writeTotal($(id), totals[key], covered, filtered.length);
    $(id + "-note").textContent = covered + " de " + filtered.length + " venda(s) com valor";
  }
  const byMethod = new Map();
  const amounts = [];
  for (const sale of filtered) {
    if (!byMethod.has(sale.methodKey)) byMethod.set(sale.methodKey, []);
    byMethod.get(sale.methodKey).push(sale);
  }
  if (!byMethod.size) {
    emptyRow($("totals"), 8, "Selecione pelo menos um meio de pagamento.");
  } else {
    const fragment = document.createDocumentFragment();
    for (const method of [...methods.values()].filter(item => item.enabled).sort(sortLabels)) {
      const items = byMethod.get(method.key);
      const group = summarize(items);
      amounts.push({ label: method.label, amount: group.gross });
      const row = document.createElement("tr");
      cell(row, method.label, false, true);
      cell(row, String(items.length), true);
      cell(row, format(group.gross), true);
      for (const key of ["fee", "net", "estimate"]) {
        writeTotal(cell(row, "", true), group[key], group[key + "Count"], items.length);
      }
      const net = group.netCount === items.length ? group.net : null;
      const difference = document.createElement("td");
      difference.className = "num";
      const input = inputNumber("Valor recebido em " + method.label, method.received, positiveMoney, (value, raw) => {
        method.received = raw;
        writeDifference(method, net, difference);
      }, "R$");
      if (method.received.trim() && positiveMoney(method.received) === null) {
        input.classList.add("invalid");
        input.setAttribute("aria-invalid", "true");
      }
      cell(row, input, true);
      row.append(difference);
      writeDifference(method, net, difference);
      fragment.append(row);
    }
    $("totals").replaceChildren(fragment);
  }
  amounts.sort((a, b) => b.amount - a.amount || sortLabels(a, b));
  renderBars($("method-chart"), amounts, "Selecione pelo menos um meio de pagamento.");
  $("check-note").textContent = "A diferença compara o recebido com o líquido completo do CSV. * indica subtotal com dados parciais.";
  renderSchedule();
}

function renderBars(container, entries, emptyMessage) {
  if (!entries.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = emptyMessage;
    container.replaceChildren(empty);
    return;
  }
  let min = 0, max = 0;
  for (const entry of entries) {
    min = Math.min(min, entry.amount);
    max = Math.max(max, entry.amount);
  }
  const range = max - min || 1;
  const baseline = (-min / range) * 100;
  const fragment = document.createDocumentFragment();
  for (const entry of entries) {
    const row = document.createElement("div");
    row.className = "plot-row";
    const name = document.createElement("span");
    name.className = "plot-label";
    name.textContent = entry.label;
    const track = document.createElement("span");
    track.className = "plot-track";
    track.setAttribute("aria-hidden", "true");
    track.style.setProperty("--zero", baseline + "%");
    const fill = document.createElement("span");
    fill.className = entry.amount < 0 ? "plot-fill negative" : "plot-fill";
    fill.style.setProperty("--left", ((Math.min(entry.amount, 0) - min) / range) * 100 + "%");
    fill.style.setProperty("--width", (Math.abs(entry.amount) / range) * 100 + "%");
    const amount = document.createElement("span");
    amount.className = "plot-value";
    amount.textContent = format(entry.amount);
    track.append(fill);
    row.append(name, track, amount);
    fragment.append(row);
  }
  container.replaceChildren(fragment);
}

function getSchedule() {
  const reported = $("source").value === "report";
  const days = new Map();
  function getGroup(date, methodKey) {
    if (!days.has(date)) days.set(date, { date, count: 0, unpriced: 0, amount: null, groups: new Map() });
    const day = days.get(date);
    if (!day.groups.has(methodKey)) {
      const key = JSON.stringify([date, methodKey]);
      day.groups.set(methodKey, { key, label: methods.get(methodKey).label, count: 0, amount: null });
    }
    return { day, group: day.groups.get(methodKey) };
  }
  let missing = 0;
  for (const sale of activeSales()) {
    const rule = rules.get(sale.ruleKey);
    const date = reported ? sale.release : sale.date === null || rule.days === null ? null : sale.date + rule.days;
    const amount = reported ? sale.net : estimatedNet(sale);
    if (date === null) { missing++; continue; }
    const { day, group } = getGroup(date, sale.methodKey);
    if (amount === null) {
      missing++;
      day.unpriced++;
      continue;
    }
    day.amount = (day.amount ?? 0) + amount;
    day.count++;
    group.amount = (group.amount ?? 0) + amount;
    group.count++;
  }
  for (const [key, raw] of dailyReceipts) {
    const [date, methodKey] = JSON.parse(key);
    if (methods.get(methodKey)?.enabled && positiveMoney(raw) !== null) getGroup(date, methodKey);
  }
  return { days: [...days.values()].sort((a, b) => a.date - b.date), missing };
}

function updateDailyReceived(day, receivedCell, differenceCell) {
  let received = 0, count = 0;
  for (const group of day.groups.values()) {
    const amount = positiveMoney(dailyReceipts.get(group.key) ?? "");
    if (amount === null) continue;
    received += amount;
    count++;
  }
  writeTotal(receivedCell, received, count, day.groups.size);
  receivedCell.title = count + " de " + day.groups.size + " meios com valor informado";
  writeDelta(count === day.groups.size && !day.unpriced ? received : null, day.amount, differenceCell);
}

function renderSchedule() {
  const { days, missing } = getSchedule();
  const chart = days.filter(day => day.amount !== null)
    .map(day => ({ label: formatDay(day.date) + (day.unpriced ? " *" : ""), amount: day.amount }));
  $("chart-basis").textContent = $("source").value === "report" ?
    "Líquido esperado nas datas de liberação do CSV." : "Líquido esperado segundo as taxas e os prazos informados.";
  renderBars($("daily-chart"), chart, "Sem previsão para os meios selecionados.");
  $("schedule-note").hidden = !missing;
  $("schedule-note").textContent = missing ?
    missing + " venda(s) sem previsão completa nesta fonte. * indica um subtotal diário com valores faltando." : "";
  if (!days.length) {
    emptyRow($("daily"), 5, "Sem previsão ou recebimentos registrados nesta seleção.");
    emptyRow($("schedule"), 5, "Nenhum recebimento para mostrar.");
    return;
  }
  const daily = document.createDocumentFragment();
  const fragment = document.createDocumentFragment();
  for (const day of days) {
    const dateLabel = formatDay(day.date);
    const row = document.createElement("tr");
    cell(row, dateLabel, false, true);
    cell(row, String(day.count), true);
    cell(row, format(day.amount) + (day.amount !== null && day.unpriced ? " *" : ""), true);
    const received = cell(row, "", true);
    const difference = cell(row, "", true);
    updateDailyReceived(day, received, difference);
    daily.append(row);
    for (const group of [...day.groups.values()].sort(sortLabels)) {
      const detail = document.createElement("tr");
      cell(detail, dateLabel, false, true);
      cell(detail, group.label);
      cell(detail, String(group.count), true);
      cell(detail, format(group.amount), true);
      const raw = dailyReceipts.get(group.key) ?? "";
      const input = inputNumber("Recebido em " + group.label + " em " + dateLabel, raw, positiveMoney, (_, value) => {
        if (value.trim()) dailyReceipts.set(group.key, value);
        else dailyReceipts.delete(group.key);
        updateDailyReceived(day, received, difference);
      }, "R$");
      if (raw.trim() && positiveMoney(raw) === null) {
        input.classList.add("invalid");
        input.setAttribute("aria-invalid", "true");
      }
      cell(detail, input, true);
      fragment.append(detail);
    }
  }
  $("daily").replaceChildren(daily);
  $("schedule").replaceChildren(fragment);
}

function extraNotice(message, error = false) {
  $("extra-note").textContent = message;
  $("extra-note").hidden = !message;
  $("extra-note").classList.toggle("error", error);
}

const openFile = () => $("file").click();
$("browse").addEventListener("click", openFile);
$("browse-empty").addEventListener("click", openFile);

const demoCSV = `Forma de Pagamento;Valor Bruto;Valor Taxa;Valor Líquido;Data da Venda;Data Prevista de Liberação;Bandeira;Parcela
Pix;350,00;0,00;350,00;24/11/2026;24/11/2026;;
Débito;219,90;3,30;216,60;24/11/2026;25/11/2026;Visa;1
Crédito;680,00;20,40;659,60;24/11/2026;27/11/2026;Mastercard;2
Pix;487,50;0,00;487,50;25/11/2026;25/11/2026;;
Crédito;540,00;16,20;523,80;25/11/2026;28/11/2026;Visa;1
Débito;193,80;2,91;190,89;26/11/2026;27/11/2026;Visa;1
Pix;124,90;0,00;124,90;26/11/2026;26/11/2026;;
Crédito;420,00;12,60;407,40;26/11/2026;29/11/2026;Visa;1`;

$("demo").addEventListener("click", () => {
  if (sales.length) {
    notice("Já existe um relatório aberto. Limpe o relatório para explorar o exemplo.");
    return;
  }
  loadVersion++;
  applyImport(importSales(demoCSV), true);
  $("dashboard").focus({ preventScroll: true });
});
$("source").addEventListener("change", renderSchedule);
$("extra-receipt").addEventListener("submit", event => {
  event.preventDefault();
  const date = calendarDay($("extra-date").value);
  const method = methods.get($("extra-method").value);
  const amount = $("extra-amount").value;
  if (date === null || !method || positiveMoney(amount) === null) {
    extraNotice("Preencha uma data, um meio e um valor válido.", true);
    return;
  }
  const key = JSON.stringify([date, method.key]);
  const existing = dailyReceipts.has(key);
  dailyReceipts.set(key, amount);
  $("extra-amount").value = "";
  renderSchedule();
  const visibility = method.enabled ? "" : " Ative este meio no filtro para ver o valor.";
  extraNotice((existing ? "Valor atualizado." : "Valor registrado.") + visibility);
});
$("clear").addEventListener("click", () => {
  loadVersion++;
  sales = [];
  rules.clear();
  methods.clear();
  dailyReceipts.clear();
  $("extra-receipt").reset();
  extraNotice("");
  $("file").value = "";
  renderControls();
  refreshFigures();
  $("dashboard").hidden = true;
  $("demo-flag").hidden = true;
  $("sections").hidden = true;
  $("start").hidden = false;
  $("period").textContent = "Acompanhe vendas e recebimentos.";
  $("clear").hidden = true;
  notice("");
  document.dispatchEvent(new Event("sales-report-changed"));
  $("browse").focus();
});
$("file").addEventListener("change", async () => {
  const file = $("file").files[0];
  if (!file) return;
  const version = ++loadVersion;
  $("file").value = "";
  try {
    const bytes = await file.arrayBuffer();
    let text;
    if (bytes.byteLength >= 2 && [0xFEFF, 0xFFFE].includes(new DataView(bytes).getUint16(0))) {
      const bigEndian = new DataView(bytes).getUint16(0) === 0xFEFF;
      text = new TextDecoder(bigEndian ? "utf-16be" : "utf-16le").decode(bytes);
    } else {
      try { text = new TextDecoder("utf-8", { fatal: true }).decode(bytes); }
      catch { text = new TextDecoder("windows-1252").decode(bytes); }
    }
    if (version === loadVersion) applyImport(importSales(text));
  } catch (error) {
    if (version !== loadVersion) return;
    const detail = ["Há aspas fora do padrão no CSV.", "Há um campo com aspas sem fechamento no CSV.", "O CSV precisa ter as colunas Forma de Pagamento e Valor Bruto no cabeçalho."];
    const message = detail.includes(error.message) ? error.message : "Falha ao ler o CSV selecionado.";
    notice(message + (sales.length ? " O relatório anterior continua em exibição." : ""), true);
  }
});
