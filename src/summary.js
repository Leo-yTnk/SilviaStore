"use strict";

{
  const button = $("gemini-generate");
  const status = $("gemini-status");
  const result = $("gemini-result");
  const cloud = document.querySelector('meta[name="silvia-runtime"][content="cloudflare"]');
  const server = cloud || location.origin === "http://127.0.0.1:4173";
  let pending;

  function resetSummary() {
    pending?.abort();
    pending = null;
    button.disabled = !server || !sales.length;
    result.textContent = "";
    result.hidden = true;
    if (!server) {
      status.textContent = "Abra a Loja Silvia pelo servidor local para usar o Gemini.";
    } else if (!sales.length) {
      status.textContent = "Importe um relatório ou abra o exemplo para gerar o resumo.";
    } else {
      status.textContent = $("demo-flag").hidden ? "Relatório pronto para resumir." : "Exemplo com dados fictícios.";
    }
  }

  document.addEventListener("sales-report-changed", resetSummary);
  resetSummary();

  button.addEventListener("click", async () => {
    if (pending || !sales.length) return;

    const request = new AbortController();
    pending = request;
    button.disabled = true;
    status.textContent = "Gerando resumo…";
    result.hidden = true;
    const { gross, net, fee, netCount, feeCount } = summarize(sales);
    const demo = !$("demo-flag").hidden;

    try {
      const response = await fetch("./api/gemini-summary", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ count: sales.length, gross, net, fee, netCount, feeCount }),
        signal: request.signal
      });
      const payload = await response.json().catch(() => null);
      if (pending !== request) return;
      if (response.status === 401) {
        location.replace('/login');
        return;
      }
      if (!response.ok || !payload?.summary) {
        status.textContent = payload?.error || "Inicie a Loja Silvia com o servidor local e tente novamente.";
        return;
      }
      result.textContent = payload.summary;
      result.hidden = false;
      status.textContent = demo ? "Resumo do exemplo fictício." : "Resumo gerado a partir do relatório aberto.";
    } catch {
      if (pending === request) status.textContent = "Falha de conexão. Tente novamente.";
    } finally {
      if (pending === request) {
        pending = null;
        button.disabled = false;
      }
    }
  });
}
