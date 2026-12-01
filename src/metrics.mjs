import { calendarDay, dayMs } from "./csv.mjs";

export const groups = {
  commercial: "Desempenho comercial", financial: "Desempenho financeiro",
  profit: "Rentabilidade", productivity: "Estoque e produtividade"
};

export const metrics = {
  gross: ["Faturamento bruto", "money", "commercial", "Valores brutos dos itens válidos"],
  revenue: ["Faturamento líquido comercial", "money", "commercial", "Bruto, descontos ou líquido comercial, inclusive devoluções"],
  coupons: ["Cupons emitidos", "number", "commercial", "Identificadores de cupons válidos"],
  ticket: ["Ticket médio", "money", "commercial", "Faturamento bruto dividido pela quantidade de vendas válidas"],
  units: ["Itens vendidos", "number", "productivity", "Quantidade por item de venda"],
  averageUnit: ["Preço médio por item", "money", "productivity", "Venda após descontos e unidades vendidas"],
  daily: ["Venda média diária", "money", "productivity", "Faturamento líquido e dias de operação decorridos"],
  discounts: ["Descontos concedidos", "money", "commercial", "Descontos por item ou diferença explícita entre bruto e líquido"],
  discountRate: ["Percentual de descontos", "percent", "commercial", "Descontos e bruto maior que zero"],
  paymentGross: ["Bruto no relatório financeiro", "money", "financial", "Transações com data de venda, meio e valor bruto"],
  fee: ["Taxas financeiras", "money", "financial", "Taxas em reais em todos os pagamentos do período"],
  feeRate: ["Taxa média de pagamento", "percent", "financial", "Taxas e base bruta sujeita a taxas"],
  net: ["Recebimento líquido previsto", "money", "financial", "Líquido após taxas por pagamento"],
  cmv: ["CMV", "money", "profit", "Custos históricos de vendas e devoluções"],
  profit: ["Lucro bruto", "money", "profit", "Faturamento líquido comercial e CMV"],
  margin: ["Margem bruta", "percent", "profit", "Lucro bruto e receita líquida positiva"],
  contributionValue: ["Contribuição", "money", "profit", "Receita, custos históricos e despesas variáveis"],
  contribution: ["Margem de contribuição", "percent", "profit", "Receita positiva, custos históricos e despesas variáveis"],
  lowStock: ["Produtos no estoque mínimo", "number", "productivity", "Saldo por SKU e estoques mínimos"]
};

export const goalKeys = ["revenue", "ticket", "coupons", "contribution", "profit"];
const minDay = calendarDay("1900-01-01");
const maxDay = calendarDay("9999-12-31");
const localDate = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit"
});
export const todaySP = (now = new Date()) => calendarDay(localDate.format(now));
export const isoDay = day => new Date(day * dayMs).toISOString().slice(0, 10);
export const weekday = day => new Date(day * dayMs).getUTCDay();
const weekStart = day => day - (weekday(day) + 6) % 7;
export const monthKey = day => isoDay(day).slice(0, 7);
export function monthRange(month) {
  const start = calendarDay(month + "-01");
  if (start === null) return null;
  const next = new Date(start * dayMs);
  next.setUTCMonth(next.getUTCMonth() + 1);
  return { start, end: +next / dayMs - 1 };
}

export function importedPeriod(data) {
  let start = Infinity, end = -Infinity;
  for (const rows of [data.items, data.payments, data.receipts, data.stock]) {
    for (const { day } of rows) {
      if (!Number.isInteger(day)) continue;
      start = Math.min(start, day);
      end = Math.max(end, day);
    }
  }
  return start <= end ? { start, end } : null;
}

export function periodFor(preset, today, from, to) {
  switch (preset) {
    case "today": return { start: today, end: today };
    case "yesterday": return { start: today - 1, end: today - 1 };
    case "week": return { start: weekStart(today), end: today };
    case "month": return { start: monthRange(monthKey(today)).start, end: today };
    case "year": return { start: calendarDay(isoDay(today).slice(0, 4) + "-01"), end: today };
    case "7": case "30": return { start: today - Number(preset) + 1, end: today };
    case "custom": {
      const start = calendarDay(from), end = calendarDay(to);
      return start !== null && end !== null && start >= minDay && end <= maxDay && start <= end && end - start <= 3660
        ? { start, end } : null;
    }
    default: return null;
  }
}

export function comparePeriod(range, comparison) {
  if (comparison === "off") return null;
  if (comparison === "year") {
    const shift = day => {
      const date = new Date(day * dayMs);
      const month = date.getUTCMonth();
      date.setUTCFullYear(date.getUTCFullYear() - 1);
      if (date.getUTCMonth() !== month) date.setUTCDate(0);
      return +date / dayMs;
    };
    return { start: shift(range.start), end: shift(range.end) };
  }
  const length = range.end - range.start + 1;
  return { start: range.start - length, end: range.start - 1 };
}

export const includesDay = (range, day) => day !== null && day >= range.start && day <= range.end;
export const difference = (current, previous) => current === null || previous === null ? null :
  { absolute: current - previous, relative: previous === 0 ? null : (current - previous) / Math.abs(previous) };
const sum = values => values.reduce((total, value) => total + value, 0);
const complete = (rows, get) => rows.length && rows.every(row => get(row) !== null) ? sum(rows.map(get)) : null;
const ratio = (value, denominator) => value !== null && denominator !== null && denominator > 0 ? value / denominator : null;
const decimalSum = rows => rows.length ? sum(rows.map(row => Math.round(row.quantity * 10000))) / 10000 : null;
const commercial = row => row.commercial ?? (row.discount === null ? null : row.gross - row.discount);
const discount = row => row.discount ?? (row.commercial === null ? null : row.gross - row.commercial);
const sign = row => row.isReturn ? -1 : 1;
const signed = get => row => get(row) === null ? null : sign(row) * get(row);

export function operatingDays(range, weekdays) {
  if (!weekdays?.length || !range || range.start > range.end) return null;
  const total = range.end - range.start + 1;
  let count = Math.floor(total / 7) * weekdays.length;
  for (let i = 0; i < total % 7; i++) if (weekdays.includes(weekday(range.start + i))) count++;
  return count;
}

function commercialMetrics(items, days = null) {
  const sales = items.filter(row => !row.isReturn);
  const coupons = sales.length ? new Set(sales.map(row => row.coupon)).size : null;
  const units = decimalSum(sales);
  const gross = complete(sales, row => row.gross);
  const discounts = complete(sales, discount);
  const revenue = complete(items, signed(commercial));
  const afterDiscounts = complete(sales, commercial);
  const cmv = complete(items, signed(row => row.cost));
  const variable = complete(items, signed(row => row.variable));
  const profit = revenue === null || cmv === null ? null : revenue - cmv;
  const contributionValue = profit === null || variable === null ? null : profit - variable;
  return { gross, revenue, coupons, units, discounts, cmv, profit, contributionValue,
    ticket: ratio(gross, coupons), averageUnit: ratio(afterDiscounts, units),
    daily: ratio(revenue, days), discountRate: ratio(discounts, gross), margin: ratio(profit, revenue),
    contribution: ratio(contributionValue, revenue) };
}

function paymentMetrics(payments) {
  const fee = complete(payments, row => row.fee);
  return { paymentGross: complete(payments, row => row.gross), fee,
    feeRate: ratio(fee, complete(payments, row => row.subject)), net: complete(payments, row => row.net) };
}

function latestStock(stock, end) {
  const latest = new Map();
  for (const row of stock) {
    if (row.day <= end && (!latest.has(row.sku) || latest.get(row.sku).day < row.day)) latest.set(row.sku, row);
  }
  return [...latest.values()];
}

const groupBy = (rows, key) => {
  const groups = new Map();
  for (const row of rows) {
    const value = key(row);
    if (!groups.has(value)) groups.set(value, []);
    groups.get(value).push(row);
  }
  return groups;
};

export function report(data, range, days = null) {
  const items = data.items.filter(row => includesDay(range, row.day));
  const hasUndatedPayments = data.payments.some(row => row.day === null);
  const payments = data.payments.filter(row => includesDay(range, row.day));
  const stock = latestStock(data.stock, range.end);
  const low = stock.filter(row => row.minimum !== null && row.balance <= row.minimum);
  const values = { ...commercialMetrics(items, days), ...paymentMetrics(hasUndatedPayments ? [] : payments),
    lowStock: stock.length && stock.every(row => row.minimum !== null) ? low.length : null };
  return { range, values, items, payments, hasUndatedPayments, stock, low, products: data.products };
}

function bin(day, bucket) {
  if (bucket === "month") return calendarDay(monthKey(day) + "-01");
  return bucket === "week" ? weekStart(day) : day;
}

function bucketDays(range, bucket) {
  const days = [];
  for (let day = range.start; day <= range.end; day++) {
    const bucketDay = bin(day, bucket);
    if (days.at(-1) !== bucketDay) days.push(bucketDay);
  }
  return days;
}

export function trends(current, previous, metric, bucket) {
  const collect = ({ items, payments, hasUndatedPayments, range }) => {
    const groups = groupBy(items, row => bin(row.day, bucket));
    const financial = groupBy(hasUndatedPayments ? [] : payments, row => bin(row.day, bucket));
    return bucketDays(range, bucket).map(day => ({ day, value: {
      ...commercialMetrics(groups.get(day) ?? []), ...paymentMetrics(financial.get(day) ?? [])
    }[metric] ?? null }));
  };
  const rows = collect(current);
  const earlier = previous ? collect(previous) : [];
  return Array.from({ length: Math.max(rows.length, earlier.length) }, (_, i) => ({ current: rows[i], previous: earlier[i] }));
}

function histogram(values, limits, label) {
  if (!values.length || values.some(value => value === null)) return [];
  const counts = Array(limits.length + 1).fill(0);
  for (const value of values) {
    const index = limits.findIndex(limit => value < limit);
    counts[index < 0 ? limits.length : index]++;
  }
  return counts.map((value, i) => ({ label: label(limits[i - 1], limits[i]), value }));
}

const daysPT = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];
export function breakdown(report) {
  const sales = report.items.filter(row => !row.isReturn);
  const coupons = [...groupBy(sales, row => row.coupon).values()].map(rows => ({
    day: rows[0].day, hour: rows.every(row => row.hour === rows[0].hour) ? rows[0].hour : null,
    value: complete(rows, commercial)
  }));
  const catalog = new Map(report.products.map(row => [row.sku, row]));
  const productRows = report.items.filter(row => row.sku || row.product);
  const category = row => row.category || catalog.get(row.sku)?.category || "Sem categoria";
  const products = [...groupBy(productRows, row => row.sku || row.product).entries()].map(([key, rows]) => ({
    label: catalog.get(key)?.product || rows[0].product || key,
    ...commercialMetrics(rows)
  }));
  const categories = report.items.some(row => category(row) !== "Sem categoria") ?
    [...groupBy(report.items, category)].map(([label, rows]) => ({ label, ...commercialMetrics(rows) })) : [];
  const hourComplete = coupons.length && coupons.every(row => row.hour !== null);
  const heat = hourComplete ? Array.from({ length: 7 }, (_, day) => ({
    label: daysPT[day], values: Array.from({ length: 24 }, () => 0)
  })) : [];
  if (hourComplete) for (const row of coupons) heat[weekday(row.day)].values[row.hour]++;
  const days = coupons.length ? daysPT.map((label, day) => ({ label, value: coupons.filter(row => weekday(row.day) === day).length })) : [];
  const hours = hourComplete ? Array.from({ length: 24 }, (_, hour) => ({
    label: String(hour).padStart(2, "0") + "h", value: sum(heat.map(row => row.values[hour]))
  })) : [];
  const byMethod = report.hasUndatedPayments ? [] : [...groupBy(report.payments, row => row.method)]
    .map(([label, rows]) => ({ label, value: sum(rows.map(row => row.gross)) }));
  const byFee = report.hasUndatedPayments ? [] : [...groupBy(report.payments, row => row.operator || row.method)]
    .map(([label, rows]) => ({ label, value: complete(rows, row => row.fee) }));
  return { products, categories, days, hours, heat, byMethod, byFee, labeled: productRows.length === report.items.length,
    couponValues: histogram(coupons.map(row => row.value), [2500, 5000, 10000, 20000],
      (from, to) => to === undefined ? "R$ " + from / 100 + " ou mais" : "R$ " + (from ?? 0) / 100 + " a < " + to)
  };
}

export function receivableDays(data, range) {
  const schedule = groupBy(data.payments.filter(row => includesDay(range, row.release)), row => row.release);
  const received = groupBy(data.receipts.filter(row => includesDay(range, row.day)), row => row.day);
  const days = [...new Set([...schedule.keys(), ...received.keys()])].sort((a, b) => a - b);
  return days.map(day => {
    const planned = groupBy(schedule.get(day) ?? [], row => row.operator ? row.operator.trim().toLowerCase() : row.method.trim().toLowerCase());
    const actual = groupBy(received.get(day) ?? [], row => row.operator ? row.operator.trim().toLowerCase() : row.method.trim().toLowerCase());
    const expected = complete(schedule.get(day) ?? [], row => row.net);
    const confirmed = complete(received.get(day) ?? [], row => row.amount);
    const comparable = planned.size === actual.size && [...planned.keys()].every(key => actual.has(key));
    return { day, expected, confirmed, gap: comparable && expected !== null && confirmed !== null ? confirmed - expected : null };
  });
}

export function receiptTrends(rows, range, bucket) {
  const groups = groupBy(rows, row => bin(row.day, bucket));
  return bucketDays(range, bucket).map(day => {
    const records = groups.get(day) ?? [];
    const aggregate = key => {
      const known = records.filter(row => row[key] !== null);
      return complete(known, row => row[key]);
    };
    return { current: { day, value: aggregate("expected") }, previous: { day, value: aggregate("confirmed") } };
  });
}

export function abc(products, key) {
  if (!products.length || products.some(row => row[key] === null || row[key] < 0)) return [];
  const ordered = products.filter(row => row[key] > 0).sort((a, b) => b[key] - a[key]);
  const total = sum(ordered.map(row => row[key]));
  let running = 0;
  return ordered.map(row => {
    const before = running / total;
    running += row[key];
    return { label: row.label, value: row[key], cumulative: running / total, grade: before < .8 ? "A" : before < .95 ? "B" : "C" };
  });
}

export function monthlyProjection(realized, range, today, weekdays, firstImportedDay) {
  if (realized === null || firstImportedDay === null || !weekdays?.length) return null;
  const elapsed = { start: range.start, end: Math.min(range.end, today) };
  const full = operatingDays(range, weekdays);
  const through = operatingDays(elapsed, weekdays);
  const firstOperatingDay = Array.from({ length: 7 }, (_, i) => range.start + i).find(day => weekdays.includes(weekday(day)));
  if (firstImportedDay > firstOperatingDay || !through || today > range.end || today < range.start) return null;
  return { value: realized * full / through, through, remaining: full - through };
}
