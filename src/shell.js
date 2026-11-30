(() => {
  "use strict";

  const overview = document.getElementById("overview-view");
  const sales = document.getElementById("sales-view");
  const moduleLinks = [...document.querySelectorAll("[data-route]")];
  const sectionLinks = [...document.querySelectorAll("#sections a")];
  const salesSections = new Set(["visao", "recebimentos", "conferencia", "regras"]);
  let currentView;

  function renderRoute({ focus = false, scroll = false } = {}) {
    const route = location.hash.slice(1);
    const isSales = route === "vendas" || salesSections.has(route);
    const view = isSales ? sales : overview;
    const changed = currentView !== view;
    currentView = view;
    overview.hidden = isSales;
    sales.hidden = !isSales;
    document.title = (isSales ? "Controle de Vendas" : "Visão geral") + " · Loja Silvia";
    for (const link of moduleLinks) {
      if (link.dataset.route === (isSales ? "vendas" : "inicio")) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    for (const link of sectionLinks) {
      if (link.hash === (salesSections.has(route) ? "#" + route : "#vendas")) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
    const target = salesSections.has(route) ? document.getElementById(route) : null;
    if (target && !target.closest("[hidden]")) {
      target.scrollIntoView();
      if (focus) {
        target.tabIndex = -1;
        target.focus({ preventScroll: true });
      }
    } else if (scroll || changed) {
      window.scrollTo(0, 0);
      if (focus) view.querySelector("h1").focus({ preventScroll: true });
    }
  }

  document.querySelector(".skip-link").addEventListener("click", event => {
    event.preventDefault();
    document.getElementById("conteudo").focus();
  });

  for (const shortcut of document.querySelectorAll("[data-sales-action]")) {
    shortcut.addEventListener("click", event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (location.hash !== "#vendas") history.pushState(null, "", "#vendas");
      renderRoute({ focus: true, scroll: true });
      const button = document.getElementById(shortcut.dataset.salesAction === "import" ? "browse" : "demo");
      button.click();
    });
  }

  for (const link of [...moduleLinks, ...sectionLinks]) {
    link.addEventListener("click", event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || link.hash !== location.hash) return;
      event.preventDefault();
      renderRoute({ focus: true, scroll: true });
    });
  }

  window.addEventListener("hashchange", () => renderRoute({ focus: true, scroll: true }));
  renderRoute();
})();
