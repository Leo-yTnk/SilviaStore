import { calendarDay, cents, decodeCSV, label, normalize, parseCSV } from "./csv.mjs";

export const fields = {
  date: ["data da venda", "data da transacao", "data", "data do recebimento", "data do deposito"],
  time: ["hora da venda", "hora", "horario"], status: ["status", "situacao"],
  canceled: ["data do cancelamento", "data de cancelamento"],
  coupon: ["cupom", "numero do cupom", "id do cupom", "codigo da venda"],
  line: ["id do item", "sequencia do item", "linha do item", "item do cupom"],
  terminal: ["caixa", "terminal", "pdv"],
  operation: ["operacao", "tipo de operacao"],
  sku: ["sku", "codigo do produto"], product: ["produto", "nome do produto"],
  category: ["categoria", "departamento"], quantity: ["quantidade", "qtd", "unidades"],
  gross: ["valor bruto", "total bruto", "valor da venda", "total bruto do item"],
  discount: ["desconto", "valor do desconto"], commercial: ["liquido comercial", "total liquido do item"],
  cost: ["custo historico total", "custo total do item"],
  variable: ["despesas variaveis do item"], method: ["forma de pagamento", "meio de pagamento", "metodo de pagamento"],
  fee: ["valor taxa", "valor da taxa", "taxa cobrada"], subject: ["valor sujeito a taxa", "base da taxa"],
  net: ["valor liquido", "total liquido"], release: ["data prevista de liberacao", "data prevista de recebimento"],
  brand: ["bandeira"], installment: ["parcela", "parcelamento", "parcelas"],
  transaction: ["codigo da transacao", "id da transacao", "id do recebimento", "id do lancamento"],
  split: ["id split"], operator: ["operadora", "adquirente"],
  amount: ["valor recebido", "valor do deposito", "valor", "valor do lancamento"],
  document: ["chave anonimizada"], purchaseItem: ["numero do item"],
  balance: ["saldo", "estoque atual", "quantidade em estoque"], minimum: ["estoque minimo", "saldo minimo"]
};

export const fieldNames = {
  date: "Data", time: "Hora", status: "Status", canceled: "Data de cancelamento",
  coupon: "Identificador do cupom", line: "Identificador da linha no cupom", terminal: "PDV/caixa",
  operation: "Operação (venda ou devolução)", sku: "SKU", product: "Nome do produto", category: "Categoria",
  quantity: "Quantidade", gross: "Valor bruto", discount: "Desconto", commercial: "Líquido comercial",
  cost: "Custo histórico total da linha", variable: "Despesa variável total da linha",
  method: "Meio de pagamento", fee: "Taxa em reais", subject: "Base bruta sujeita a taxas",
  net: "Líquido após taxas", release: "Data prevista de liberação", brand: "Bandeira",
  installment: "Parcela", transaction: "Identificador da transação", split: "Identificador do split",
  document: "Identificador da NF-e", purchaseItem: "Número do item da NF-e",
  operator: "Operadora", amount: "Valor", balance: "Saldo", minimum: "Estoque mínimo"
};

export const profiles = {
  items: { label: "Vendas · relatório detalhado", required: ["date", "coupon", "line", "quantity", "gross"],
    optional: ["terminal", "time", "status", "canceled", "operation", "sku", "product", "category", "discount", "commercial", "cost", "variable"] },
  payments: { label: "Vendas · relatório da operadora", required: ["method", "gross"],
    optional: ["date", "coupon", "terminal", "transaction", "split", "status", "canceled", "operator", "fee", "subject", "net", "release", "brand", "installment"] },
  receipts: { label: "Extrato · recebimentos confirmados", required: ["date", "method", "transaction", "amount"],
    optional: ["operator"] },
  products: { label: "Cadastro de produtos", required: ["sku", "product"], optional: ["category"] },
  stock: { label: "Estoque · posição por data", required: ["date", "sku", "balance"], optional: ["minimum"] },
  purchases: { label: "NF-e XML · itens da nota", required: ["document", "purchaseItem", "date", "sku", "product", "quantity", "gross"], optional: [] },
  finance: { label: "Relatório financeiro · lançamentos", required: ["date", "transaction", "amount"], optional: [] }
};

const approved = new Set(["aprovada", "aprovado", "approved", "paga", "pago", "paid", "confirmada", "confirmado",
  "concluida", "concluido", "liquidada", "liquidado", "recebida", "recebido", "finalizada", "finalizado", "emitida", "emitido", "valida", "valido"]);
const returns = new Set(["devolucao", "devolvida", "devolvido", "estorno", "estornada", "estornado"]);
const canceled = new Set(["cancelada", "cancelado", "invalida", "invalido", "negada", "negado", "recusada", "recusado", "pendente"]);
const empty = value => !value || /^[-–—]+$/.test(value);
const identity = (...parts) => JSON.stringify(parts);
const tz = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hourCycle: "h23" });

export function dateAndHour(value, clock = "") {
  if (/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(value) && calendarDay(value) !== null) {
    const instant = new Date(value);
    if (Number.isFinite(+instant)) {
      const parts = Object.fromEntries(tz.formatToParts(instant).map(({ type, value }) => [type, value]));
      return { day: calendarDay([parts.year, parts.month, parts.day].join("-")), hour: Number(parts.hour) };
    }
  }
  const hour = /^([01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$/.exec(clock || value.split(/[ T]/)[1] || "");
  return { day: calendarDay(value), hour: hour ? Number(hour[1]) : null };
}

export function detectTable(text) {
  text = text.replace(/^\uFEFF/, "").trimStart();
  const first = text.split(/\r?\n/, 1)[0];
  const separators = [";", ",", "\t"].map(separator => {
    try { return { separator, width: parseCSV(first, separator)[0]?.length || 0 }; }
    catch { return { separator, width: 0 }; }
  }).sort((a, b) => b.width - a.width);
  if (separators[0].width < 2) throw new Error("Selecione um CSV com cabeçalho e colunas separadas por ponto e vírgula, vírgula ou tabulação.");
  const [headers, ...rows] = parseCSV(text, separators[0].separator);
  if (!rows.length) throw new Error("O CSV só contém o cabeçalho.");
  const matches = Object.keys(profiles).filter(kind => profiles[kind].required.every(key => autoMapping(headers, kind)[key] >= 0));
  const suggested = matches.includes("items") ? "items" : matches.includes("payments") ? "payments" :
    matches.includes("receipts") ? "receipts" : matches.includes("stock") ? "stock" : matches[0];
  return { headers, rows, suggested };
}

export function autoMapping(headers, kind) {
  const profile = profiles[kind];
  const keys = [...profile.required, ...profile.optional];
  const normalized = headers.map(normalize);
  const used = new Set();
  return Object.fromEntries(keys.map(key => {
    const index = normalized.findIndex((header, i) => fields[key].includes(header) && !used.has(i));
    used.add(index);
    return [key, index];
  }));
}

function numericQuantity(value) {
  const parsed = /^-?\d{1,9}(?:[.,]\d{1,4})?$/.test(value) ? Number(value.replace(",", ".")) : null;
  return Number.isFinite(parsed) ? parsed : null;
}

export function normalizeRows(table, kind, mapping) {
  const profile = profiles[kind];
  const mapped = [...profile.required, ...profile.optional].filter(key => mapping[key] >= 0);
  if (profile.required.some(key => !mapped.includes(key))) throw new Error("Mapeie todas as colunas obrigatórias.");
  if (new Set(mapped.map(key => mapping[key])).size !== mapped.length) throw new Error("Use uma coluna diferente para cada campo.");

  const records = [], errors = [];
  let excluded = 0;
  table.rows.forEach((row, index) => {
    const get = key => label(row[mapping[key]] ?? "");
    const monetary = key => {
      if (empty(get(key))) return null;
      const value = cents(get(key));
      if (value === null || Math.abs(value) >= 1e10) throw new Error(fieldNames[key] + " inválido.");
      return value;
    };
    const qty = key => {
      if (empty(get(key))) return null;
      const value = numericQuantity(get(key));
      if (value === null) throw new Error(fieldNames[key] + " inválido.");
      return value;
    };
    try {
      if (row.length !== table.headers.length) throw new Error("Número de colunas diferente do cabeçalho.");
      const status = normalize(get("status"));
      const operation = normalize(get("operation"));
      const isReturn = returns.has(status) || returns.has(operation);
      if (!empty(get("canceled")) || canceled.has(status) || canceled.has(operation) || (kind === "payments" && isReturn)) {
        excluded++;
        return;
      }
      if (!empty(status) && !approved.has(status) && !isReturn) throw new Error("Status de venda desconhecido.");
      if (!empty(operation) && !isReturn && !["venda", "saida"].includes(operation)) throw new Error("Operação comercial desconhecida.");
      for (const key of profile.required) if (empty(get(key))) throw new Error(fieldNames[key] + " obrigatório.");
      if (mapped.some(key => get(key).length > 180)) throw new Error("Campo mapeado excede 180 caracteres.");
      const { day, hour } = dateAndHour(get("date"), get("time"));
      const release = dateAndHour(get("release")).day;
      if ((!empty(get("date")) && day === null) || (!empty(get("release")) && release === null)) throw new Error("Data inválida.");
      if (!empty(get("time")) && hour === null) throw new Error("Horário inválido.");
      const rawSku = get("sku"), sku = empty(rawSku) ? null : rawSku;
      const method = get("method"), operator = get("operator"), tx = get("transaction");
      const coupon = !empty(get("coupon")) ? identity(day, get("terminal"), get("coupon")) : null;
      let record;
      if (kind === "items") {
        const quantity = qty("quantity"), gross = monetary("gross"), discount = monetary("discount");
        const commercial = monetary("commercial"), cost = monetary("cost"), variable = monetary("variable");
        if (!isReturn && (quantity <= 0 || [gross, discount, commercial, cost, variable].some(value => value < 0))) {
          throw new Error("Venda com quantidade ou valor negativo. Identifique devoluções na coluna Operação.");
        }
        if (discount !== null && Math.abs(discount) > Math.abs(gross)) throw new Error("Desconto maior que o valor bruto.");
        if (commercial !== null && Math.abs(commercial) > Math.abs(gross)) throw new Error("Líquido comercial maior que o valor bruto.");
        if (commercial !== null && discount !== null && Math.abs(gross) - Math.abs(discount) !== Math.abs(commercial)) {
          throw new Error("Bruto, desconto e líquido comercial não conciliam.");
        }
        record = { id: identity(coupon, get("line")), day, hour, coupon, sku, product: get("product"),
          category: get("category"), isReturn, quantity: Math.abs(quantity), gross: Math.abs(gross),
          discount: discount === null ? null : Math.abs(discount),
          commercial: commercial === null ? null : Math.abs(commercial),
          cost: cost === null ? null : Math.abs(cost), variable: variable === null ? null : Math.abs(variable) };
      } else if (kind === "payments") {
        const gross = monetary("gross"), fee = monetary("fee"), subject = monetary("subject"), net = monetary("net");
        if (gross < 0 || fee < 0 || subject < 0 || net < 0 || subject > gross) throw new Error("Valor de pagamento inválido.");
        record = { id: empty(tx) ? null : identity(normalize(operator), tx, get("split")), day, release, coupon,
          gross, fee, subject, net, method, operator, brand: get("brand"), installment: get("installment") };
      } else if (kind === "purchases") {
        const quantity = qty("quantity"), gross = monetary("gross");
        if (quantity <= 0 || gross < 0) throw new Error("Item de NF-e com quantidade ou valor inválido.");
        record = { id: identity(get("document"), get("purchaseItem")), day, sku, product: get("product"), quantity, gross };
      } else if (kind === "products") {
        record = { id: sku, sku, product: get("product"), category: get("category") };
      } else if (kind === "stock") {
        const minimum = qty("minimum");
        if (minimum !== null && minimum < 0) throw new Error("Estoque mínimo não pode ser negativo.");
        record = { id: identity(day, sku), day, sku, balance: qty("balance"), minimum };
      } else {
        record = { id: identity(normalize(operator), tx), day, amount: monetary("amount"), method, operator };
      }
      records.push({ row: index + 2, record });
    } catch (error) {
      errors.push({ row: index + 2, message: error.message });
    }
  });
  return { records, errors, excluded };
}

async function sha256(bytes) {
  return [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))]
    .map(value => value.toString(16).padStart(2, "0")).join("");
}

export async function readInvoice(text) {
  if (/<!DOCTYPE|<!ENTITY/i.test(text)) throw new Error("O XML não pode declarar entidades ou DTD.");
  const doc = new DOMParser().parseFromString(text, "application/xml");
  const namespace = "http://www.portalfiscal.inf.br/nfe";
  const root = doc.documentElement;
  const children = (parent, name) => [...(parent?.children ?? [])]
    .filter(node => node.namespaceURI === namespace && node.localName === name);
  const child = (parent, name) => children(parent, name)[0];
  const value = (node, name) => child(node, name)?.textContent.trim() ?? "";
  if (root.namespaceURI !== namespace || root.localName !== "nfeProc") {
    throw new Error("Use o XML processado da NF-e (nfeProc), com o protocolo de autorização.");
  }
  const info = child(child(root, "NFe"), "infNFe");
  const protocol = child(child(root, "protNFe"), "infProt");
  const id = /^NFe(\d{44})$/.exec(info?.getAttribute("Id") ?? "")?.[1];
  const identification = child(info, "ide");
  if (!id || id !== value(protocol, "chNFe") || !["100", "150"].includes(value(protocol, "cStat")) ||
      value(identification, "mod") !== "55" || value(identification, "tpAmb") !== "1") {
    throw new Error("NF-e de produção sem protocolo de autorização compatível. Confira o XML de origem.");
  }
  const document = await sha256(new TextEncoder().encode(id));
  const headers = ["Chave anonimizada", "Número do item", "Data", "SKU", "Produto", "Quantidade", "Valor bruto"];
  const date = value(identification, "dhEmi") || value(identification, "dEmi");
  const rows = children(info, "det").map(det => {
    const product = child(det, "prod");
    const rawQuantity = value(product, "qCom");
    const quantity = rawQuantity.includes(".") ? rawQuantity.replace(/0+$/, "").replace(/\.$/, "") : rawQuantity;
    return [document, det.getAttribute("nItem") ?? "", date, value(product, "cProd"), value(product, "xProd"),
      quantity, value(product, "vProd")];
  });
  if (!rows.length) throw new Error("O XML não contém itens de NF-e.");
  return { headers, rows, suggested: "purchases", xml: true };
}

export async function readImport(file) {
  if (file.size > 5_000_000) throw new Error("O limite por arquivo é de 5 MB.");
  const bytes = await file.arrayBuffer();
  const text = decodeCSV(bytes);
  const hash = await sha256(bytes);
  const parsed = text.trimStart().startsWith("<") ? await readInvoice(text) : detectTable(text);
  return { ...parsed, hash };
}

function sameRecord(first, second) {
  return JSON.stringify(first) === JSON.stringify(second);
}

export function validateBatch(batches, kind, hash, parsed) {
  if (batches.some(batch => batch.hash === hash && !batch.reversed)) throw new Error("Este arquivo já foi importado.");
  const previous = batches.filter(batch => batch.kind === kind && !batch.reversed).flatMap(batch => batch.records);
  const active = new Map(previous.filter(row => row.id !== null).map(row => [row.id, row]));
  let duplicates = 0;
  const records = [], errors = [...parsed.errors];
  const incoming = new Map();
  const unidentified = parsed.records.some(({ record }) => record.id === null);
  if (kind === "payments" && previous.length && (unidentified || previous.some(row => row.id === null))) {
    const before = previous.map(row => row.day);
    const after = parsed.records.map(({ record }) => record.day);
    const extent = days => days.reduce(([low, high], day) => [Math.min(low, day), Math.max(high, day)], [Infinity, -Infinity]);
    const [first, last] = extent(before), [start, end] = extent(after);
    if (before.includes(null) || after.includes(null) || (first <= end && start <= last)) {
      throw new Error("Arquivos de pagamento com períodos sobrepostos ou datas ausentes precisam de identificadores de transação em todas as linhas.");
    }
  }
  for (const { row, record } of parsed.records) {
    const known = incoming.get(record.id) ?? active.get(record.id);
    if (known) {
      if (sameRecord(known, record)) duplicates++;
      else errors.push({ row, message: "Identificador repetido com dados diferentes. Revise a origem ou reverta o lote antigo." });
    } else {
      if (record.id !== null) incoming.set(record.id, record);
      records.push(record);
    }
  }
  return { records, errors, duplicates, excluded: parsed.excluded };
}
