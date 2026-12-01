import { formatDay } from "./csv.mjs";
import { autoMapping, fieldNames, normalizeRows, profiles, readImport, validateBatch } from "./imports.mjs";
import { store } from "./bi-store.mjs";
import { $, dateTime, el, empty, table, valueOf } from "./bi-ui.mjs";
import { reveal, setBusy } from "./motion.mjs";

const profileSelect = $("import-kind");
for (const [kind, profile] of Object.entries(profiles)) profileSelect.add(new Option(profile.label, kind));
let pending;
let sequence = 0;

function flash(message, error = false, busy = false) {
  const status = $("import-status");
  setBusy(status, message, busy);
  status.classList.toggle("error", error);
  reveal(status);
}

function selectedKind() { return profileSelect.value; }
function result(state = store.state) {
  const kind = selectedKind();
  const mapping = Object.fromEntries([...$("import-mapping").querySelectorAll("select")].map(select => [select.name, Number(select.value)]));
  const parsed = normalizeRows(pending, kind, mapping);
  return validateBatch(state.batches, kind, pending.hash, parsed);
}

function sample(kind, records) {
  const day = row => row.day == null ? "Sem data" : formatDay(row.day);
  if (kind === "payments") return table(["Data", "Meio", "Bruto", "Taxas", "Líquido"], records.map(row => [
    day(row), row.method, valueOf(row.gross, "money"), valueOf(row.fee, "money"), valueOf(row.net, "money")
  ]));
  if (kind === "items") return table(["Data", "Produto", "Quantidade", "Bruto", "Operação"], records.map(row =>
    [day(row), row.product || row.sku || "—", row.quantity, valueOf(row.gross, "money"), row.isReturn ? "Devolução" : "Venda"]));
  if (kind === "purchases") return table(["Emissão", "SKU do fornecedor", "Produto", "Quantidade", "Subtotal bruto"], records.map(row =>
    [day(row), row.sku, row.product, row.quantity, valueOf(row.gross, "money")]));
  if (kind === "products") return table(["SKU", "Produto", "Categoria"], records.map(row => [row.sku, row.product, row.category || "—"]));
  if (kind === "stock") return table(["Data", "SKU", "Saldo", "Estoque mínimo"], records.map(row => [day(row), row.sku, row.balance, row.minimum ?? "—"]));
  return table(["Data", "Meio", "Valor"], records.map(row => [day(row), row.method || "—", valueOf(row.amount, "money")]));
}

function errorReport(errors) {
  const details = el("details");
  details.append(el("summary", "Relatório de erros (" + errors.length + ")"),
    table(["Registro (cabeçalho = 1)", "Motivo"], errors.slice(0, 100).map(error => [error.row, error.message])));
  if (errors.length > 100) {
    details.append(el("p", "Exibindo os primeiros 100 erros.", "muted"));
    const download = el("button", "Baixar relatório completo");
    download.type = "button";
    download.addEventListener("click", () => {
      const url = URL.createObjectURL(new Blob([["Registro;Motivo", ...errors.map(error => error.row + ";“" + error.message + "”")].join("\n")],
        { type: "text/csv;charset=utf-8" }));
      const link = el("a");
      link.href = url;
      link.download = "erros-de-importacao.csv";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    details.append(download);
  }
  return details;
}

function preview() {
  $("import-errors").replaceChildren();
  $("import-sample").replaceChildren();
  $("import-info").classList.remove("error");
  try {
    const { records, duplicates, errors, excluded } = result();
    $("import-confirm").disabled = !records.length;
    $("import-info").textContent = [
      records.length + " novos", duplicates + " duplicados", excluded + " excluídos", errors.length + " inválidos"
    ].join(" · ") + ". Somente os registros novos e válidos serão gravados.";
    $("import-sample").append(sample(selectedKind(), records.slice(0, 8)));
    if (errors.length) $("import-errors").append(errorReport(errors));
  } catch (error) {
    $("import-confirm").disabled = true;
    $("import-info").textContent = error.message;
    $("import-info").classList.add("error");
  }
}

function renderMapping() {
  const kind = selectedKind();
  const profile = profiles[kind];
  const mapping = autoMapping(pending.headers, kind);
  const fields = [...profile.required, ...profile.optional].map(key => {
    const required = profile.required.includes(key);
    const label = el("label", fieldNames[key] + (required ? " *" : ""));
    const select = el("select", null, "silvia-select");
    select.name = key;
    select.add(new Option("Não mapear", "-1"));
    pending.headers.forEach((header, i) => select.add(new Option((header.trim() || "Coluna") + " · " + (i + 1), i)));
    select.value = String(mapping[key]);
    select.disabled = !!pending.xml;
    select.addEventListener("change", preview);
    label.append(select);
    return label;
  });
  $("import-mapping").replaceChildren(...fields);
  $("mapping-details").open = profile.required.some(key => mapping[key] < 0);
  preview();
}

function openPayment(batch) {
  document.dispatchEvent(new CustomEvent("open-payment-batch", { detail: batch }));
}

function hidePreview() {
  pending = null;
  $("import-preview").hidden = true;
  $("import-mapping").replaceChildren();
  $("import-sample").replaceChildren();
  $("import-errors").replaceChildren();
}

$("bi-file").addEventListener("change", async event => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = "";
  const version = ++sequence;
  hidePreview();
  flash("Lendo o arquivo localmente.", false, true);
  try {
    const detected = await readImport(file);
    if (version !== sequence) return;
    pending = detected;
    for (const option of profileSelect.options) option.disabled = !!pending.xml ? option.value !== "purchases" : option.value === "purchases";
    profileSelect.value = pending.suggested || "items";
    $("import-preview").hidden = false;
    flash(pending.xml ? "Confira os itens da NF-e. A importação registra o documento para revisão e ainda não altera estoque nem custos." :
      "Confira o tipo e as colunas. Importe somente relatórios com registros finalizados quando a origem não informar status.");
    renderMapping();
  } catch (error) {
    if (version === sequence) flash(error.message, true);
  }
});
profileSelect.addEventListener("change", renderMapping);
$("import-cancel").addEventListener("click", () => {
  hidePreview();
  flash("Prévia descartada.");
});
$("import-confirm").addEventListener("click", async () => {
  const current = pending;
  const kind = selectedKind();
  const button = $("import-confirm");
  flash("Validando os registros e salvando o lote.", false, true);
  const fileInput = $("bi-file");
  button.disabled = fileInput.disabled = profileSelect.disabled = $("import-cancel").disabled = true;
  for (const select of $("import-mapping").querySelectorAll("select")) select.disabled = true;
  try {
    let created;
    await store.change(state => {
      const { records, duplicates, errors, excluded } = result(state);
      if (!records.length) throw new Error("Nenhum registro novo disponível.");
      created = { kind, hash: current.hash, created: new Date().toISOString(),
        records, duplicates, errors, excluded, size: records.length, reversed: null };
      return { ...state, batches: [...state.batches, created] };
    });
    hidePreview();
    flash(created.size + " registros adicionados ao painel.");
    if (created.kind === "payments") openPayment(created);
  } catch (error) {
    if (pending) preview();
    flash(error.message, true);
  } finally {
    fileInput.disabled = profileSelect.disabled = $("import-cancel").disabled = false;
    for (const select of $("import-mapping").querySelectorAll("select")) select.disabled = !!pending?.xml;
  }
});

function renderHistory() {
  const history = [...store.state.batches].reverse();
  const target = $("import-history");
  if (!history.length) {
    target.replaceChildren(empty("Nenhum arquivo confirmado nesta base."));
    return;
  }
  target.replaceChildren(table(["Importado em", "Tipo", "Registros", "Situação", "Ações"], history.map(batch => {
    const actions = el("div", null, "actions");
    if (!batch.reversed) {
      if (batch.kind === "payments") {
        const open = el("button", "Abrir em Vendas");
        open.addEventListener("click", () => openPayment(batch));
        actions.append(open);
      }
      const reverse = el("button", "Reverter");
      reverse.addEventListener("click", async () => {
        if (!confirm("Reverter este lote e retirar os registros dele dos indicadores?")) return;
        try {
          await store.change(state => ({ ...state, batches: state.batches.map(row =>
            row.hash === batch.hash && row.created === batch.created && !row.reversed ?
              { ...row, records: [], reversed: new Date().toISOString() } : row) }));
          flash("Lote revertido. Os indicadores foram recalculados.");
        } catch (error) { flash(error.message, true); }
      });
      actions.append(reverse);
    }
    if (batch.errors.length) actions.append(errorReport(batch.errors));
    return [dateTime(batch.created), profiles[batch.kind].label, batch.size,
      batch.reversed ? "Revertido em " + dateTime(batch.reversed) : "Ativo", actions];
  })));
}

function renderStorage() {
  $("storage-mode").textContent = store.durable ? "Persistência local ativa neste perfil do navegador." :
    store.canPersist ? "Os dados ficam na aba atual. Em um computador de uso exclusivo da loja, você pode salvá-los neste perfil do navegador." :
      "Os dados operacionais ficam na aba atual. O armazenamento compartilhado ainda não foi habilitado.";
  const toggle = $("storage-toggle");
  toggle.hidden = !store.canPersist;
  toggle.textContent = store.durable ? "Desativar e apagar cópia salva" : "Ativar persistência local";
}

$("storage-toggle").addEventListener("click", async () => {
  if (store.durable && !confirm("Apagar a cópia salva neste navegador? A aba atual mantém os dados até ser fechada.")) return;
  try {
    await store.setDurable(!store.durable);
    $("storage-status").textContent = "Preferência atualizada.";
  } catch (error) {
    $("storage-status").textContent = error.message;
  }
});

document.addEventListener("bi-updated", renderHistory);
document.addEventListener("bi-updated", renderStorage);
renderHistory();
renderStorage();
