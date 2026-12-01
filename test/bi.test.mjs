import assert from "node:assert/strict";
import test from "node:test";
import { calendarDay, cents, decodeCSV } from "../src/csv.mjs";
import { autoMapping, dateAndHour, detectTable, normalizeRows, readImport, validateBatch } from "../src/imports.mjs";
import { abc, breakdown, comparePeriod, difference, monthlyProjection, operatingDays, periodFor,
  receivableDays, report, todaySP, trends } from "../src/metrics.mjs";
import { diagnosisInput, validateDiagnosis } from "../src/diagnosis-contract.mjs";

const day = calendarDay("2026-11-30");
const range = { start: day, end: day };
const data = { items: [], payments: [], stock: [], products: [], receipts: [] };
const input = (kind, csv) => {
  const table = detectTable(csv);
  return normalizeRows(table, kind, autoMapping(table.headers, kind));
};
const records = (kind, csv) => input(kind, csv).records.map(({ record }) => record);
const items = `Data da venda;Hora;Cupom;ID do item;Produto;Quantidade;Valor bruto;Desconto;Custo histórico total;Despesas variáveis do item;Status;Operação
30/11/2026;09:35;A;1;Café;2;8,20;0,10;4,00;0,50;Confirmada;Venda
30/11/2026;09:35;A;2;Bolo;1;6,80;0,90;2,00;0,15;Confirmada;Venda
30/11/2026;11:00;B;1;Café;3;12,30;0,00;5,10;0,40;Confirmada;Venda
30/11/2026;11:30;C;1;Bolo;1;6,80;0,00;2,00;0,15;Cancelada;Venda
30/11/2026;11:30;D;1;Bolo;-1;-6,80;-0,50;-2,00;-0,15;Confirmada;Devolução`;
const payments = `Data da venda;Cupom;Código da Transação;ID Split;Forma de Pagamento;Valor bruto;Valor taxa;Valor líquido;Base da taxa;Data prevista de liberação
30/11/2026;A;P1;1;Crédito;5,00;0,30;4,70;5,00;02/12/2026
30/11/2026;A;P1;2;Pix;9,00;0,00;9,00;0,00;02/12/2026
30/11/2026;B;P2;;Pix;12,30;0,00;12,30;0,00;02/12/2026`;

test("cupons distintos, múltiplas linhas e pagamentos, devoluções e custos históricos", () => {
  const parsed = input("items", items);
  assert.deepEqual([parsed.excluded, parsed.errors.length], [1, 0]);
  const current = report({ ...data, items: parsed.records.map(({ record }) => record), payments: records("payments", payments) }, range, 1);
  const { values } = current;
  assert.equal(values.gross, 2730);
  assert.equal(values.discounts, 100);
  assert.equal(values.revenue, 2000);
  assert.equal(values.coupons, 2);
  assert.equal(values.ticket, 1365);
  assert.equal(trends(current, null, "ticket", "day")[0].current.value, 1365);
  assert.equal(values.units, 6);
  assert.equal(values.daily, 2000);
  assert.equal(values.cmv, 910);
  assert.equal(values.profit, 1090);
  assert.equal(values.margin, .545);
  assert.equal(values.contributionValue, 1000);
  assert.equal(values.contribution, .5);
  assert.equal(values.net, 2600);
  assert.equal(values.paymentGross, 2630);
  assert.equal(values.feeRate, .06);
  assert.equal(breakdown(current).heat[1].values[9], 1);
  assert.equal(breakdown(current).heat[1].values[11], 1);
  assert.equal(report({ ...data, items: current.items, stock: [{ day, sku: "1", minimum: 1, balance: 4 }] }, range).values.cmv, 910);
});

test("ausência de valores, denominador zero e custos parciais permanecem indisponíveis", () => {
  const rows = records("items", items);
  rows[0].discount = null;
  rows[0].cost = null;
  const values = report({ ...data, items: rows }, range, 0).values;
  assert.equal(values.gross, 2730);
  assert.equal(values.cmv, null);
  assert.equal(values.profit, null);
  assert.equal(values.ticket, 1365);
  assert.equal(values.daily, null);
  const pay = records("payments", payments).map(row => ({ ...row, subject: 0 }));
  assert.equal(report({ ...data, payments: pay }, range).values.feeRate, null);
  assert.equal(report(data, range).values.coupons, null);
  assert.equal(report(data, range).values.ticket, null);
  assert.equal(difference(100, 0).relative, null);
  assert.equal(report({ ...data, payments: [...pay, { ...pay[0], day: null }] }, range).values.paymentGross, null);
});

test("centavos exatos, delimitador, decodificação e datas de São Paulo", () => {
  assert.equal(cents("R$ 2.036,17"), 203617);
  assert.equal(cents("0,10") + cents("0,20"), 30);
  assert.equal(cents("0,001"), null);
  assert.equal(cents("123.45"), 12345);
  assert.equal(calendarDay("31/02/2026"), null);
  assert.deepEqual(dateAndHour("2026-12-01T01:35:00Z"), { day, hour: 22 });
  assert.deepEqual(dateAndHour("30/11/2026 08:15"), { day, hour: 8 });
  assert.equal(todaySP(new Date("2026-12-01T01:20:00Z")), day);
  const csv = detectTable('Cupom,Produto,Quantidade\nB,"Maçã, pequena",2');
  assert.deepEqual(csv.rows[0], ["B", "Maçã, pequena", "2"]);
  assert.equal(decodeCSV(Uint8Array.of(0xff, 0xfe, 0x61, 0).buffer), "a");
  assert.equal(decodeCSV(Uint8Array.of(0xe9).buffer), "é");
});

test("arquivos duplicados, períodos sobrepostos, conflitos e reversões", async () => {
  const prior = validateBatch([], "payments", "first", input("payments", payments));
  const batches = [{ kind: "payments", hash: "first", records: prior.records }];
  assert.throws(() => validateBatch(batches, "payments", "first", input("payments", payments)), /já foi importado/);
  const overlap = payments + "\n01/12/2026;A;P3;;Pix;8;0;8;0;02/12/2026";
  const added = validateBatch(batches, "payments", "second", input("payments", overlap));
  assert.equal(added.duplicates, 3);
  assert.equal(added.records.length, 1);
  const changed = payments.replace("4,70", "4,60");
  const conflict = validateBatch(batches, "payments", "third", input("payments", changed));
  assert.equal(conflict.errors.length, 1);
  assert.equal(conflict.records.length, 0);
  const noIdentity = payments.replaceAll(/;P\d+;/g, ";;");
  assert.throws(() => validateBatch(batches, "payments", "other", input("payments", noIdentity)), /sobrepostos/);
  assert.equal(validateBatch([{ ...batches[0], reversed: "now" }], "payments", "first", input("payments", payments)).records.length, 3);
  const one = await readImport(new File([payments], "pagamentos.csv"));
  const two = await readImport(new File([payments], "outro-nome.csv"));
  assert.equal(one.hash, two.hash);
  assert.match(one.hash, /^[a-f\d]{64}$/);
});

test("períodos equivalentes, série sem zeros inferidos, calendário e projeção", () => {
  assert.deepEqual(comparePeriod(periodFor("7", day), "previous"), { start: day - 13, end: day - 7 });
  assert.deepEqual(comparePeriod({ start: calendarDay("2024-02-29"), end: calendarDay("2024-02-29") }, "year"),
    { start: calendarDay("2023-02-28"), end: calendarDay("2023-02-28") });
  assert.equal(periodFor("custom", day, "2026-12-01", "2026-11-30"), null);
  const values = report({ ...data, items: records("items", items) }, { start: day - 1, end: day });
  assert.deepEqual(trends(values, null, "gross", "day").map(row => row.current.value), [null, 2730]);
  const week = { start: day, end: day + 6 };
  assert.equal(operatingDays(week, [1, 2, 3, 4, 5]), 5);
  assert.deepEqual(monthlyProjection(6000, week, day + 2, [1, 2, 3, 4, 5], day), { value: 10000, through: 3, remaining: 2 });
  assert.equal(monthlyProjection(6000, week, day + 2, [1, 2, 3, 4, 5], day + 1), null);
});

test("compara recebimentos por dia com cobertura compatível e calcula Curva ABC", () => {
  const date = day + 2;
  const paymentsInput = records("payments", payments);
  const sample = { ...data, payments: paymentsInput, receipts: [{ day: date, method: "Pix", amount: 2100 }] };
  assert.deepEqual(receivableDays(sample, { start: date, end: date }), [{ day: date, expected: 2600, confirmed: 2100, gap: null }]);
  sample.receipts.push({ day: date, method: "Crédito", amount: 470 });
  assert.equal(receivableDays(sample, { start: date, end: date })[0].gap, -30);
  assert.deepEqual(abc([{ label: "A", revenue: 80 }, { label: "B", revenue: 15 }, { label: "C", revenue: 5 }], "revenue")
    .map(row => row.grade), ["A", "B", "C"]);
});

test("diagnóstico recebe agregados e rejeita recomendações com evidência indisponível", () => {
  assert.equal(diagnosisInput({ current: { gross: 100 }, previous: null, names: ["fixture"] }), null);
  assert.equal(diagnosisInput({ current: { gross: "100" }, previous: null }), null);
  const input = diagnosisInput({ current: { gross: 100, ticket: null }, previous: null });
  const sample = { executive: "Período importado", diagnosis: "Há dados de bruto", positives: [], problems: [], hypotheses: [],
    opportunities: [], actions: [{ problem: "Falta ticket", evidence: "ticket", basis: "lacuna", action: "Importar cupons",
      impact: "Cobertura maior", priority: "alta", metric: "ticket" }], indicators: ["gross"] };
  assert.deepEqual(validateDiagnosis(sample, input), sample);
  assert.equal(validateDiagnosis({ ...sample, actions: [{ ...sample.actions[0], basis: "comparativo" }] }, input), null);
});
