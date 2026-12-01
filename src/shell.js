(() => {
  "use strict";
  const nav = document.getElementById("primary-nav");
  const toggle = document.getElementById("nav-toggle");
  const shell = document.querySelector(".app-shell");
  const mobile = matchMedia("(max-width: 760px)");
  const routes = {
    inicio: "overview", vendas: "sales", dados: "data", inteligencia: "intelligence",
    "financeiro-recebimentos": "finance", planejamento: "planning", configuracoes: "settings"
  };
  const future = {
    produtos: "Cadastro e catálogo de produtos. A importação de cadastro está disponível na Central de dados.",
    estoque: "Movimentações, inventários e reposição. Os saldos importados já alimentam os alertas da Visão geral.",
    compras: "Fornecedores, compras e entradas de estoque. A Central de dados já permite revisar e guardar itens de NF-e.",
    fluxo: "Controle de entradas e saídas de caixa. A Central de dados já recebe lançamentos em CSV.",
    custos: "Custo médio ponderado móvel, histórico de custos e formação de preço.",
    resultados: "Demonstrativos gerenciais. A Visão geral calcula margens se o relatório incluir os custos históricos.",
    marketing: "Campanhas, calendário de divulgação e acompanhamento de resultados."
  };
  const sections = new Set(["visao", "recebimentos", "conferencia", "regras"]);
  const views = [...document.querySelectorAll("main > .view")];
  let currentView;
  let compact = false;

  function renderMenu(expanded = !mobile.matches && !compact) {
    const closedOnMobile = mobile.matches && !expanded;
    if (closedOnMobile && nav.contains(document.activeElement)) toggle.focus();
    nav.inert = closedOnMobile;
    shell.classList.toggle("nav-compact", !mobile.matches && !expanded);
    nav.classList.toggle("mobile-open", mobile.matches && expanded);
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.setAttribute("aria-label", expanded ? "Recolher menu" : "Abrir menu");
  }

  function renderRoute(focus = false) {
    const hash = location.hash.slice(1);
    const route = sections.has(hash) ? "vendas" : Object.hasOwn(routes, hash) || Object.hasOwn(future, hash) ? hash : "inicio";
    const view = document.getElementById((routes[route] || "future") + "-view");
    const changed = currentView !== view;
    currentView = view;
    for (const candidate of views) candidate.hidden = candidate !== view;
    for (const link of nav.querySelectorAll("[data-route]")) {
      if (link.dataset.route === route) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    for (const link of document.querySelectorAll("#sections a")) {
      if (link.hash === (sections.has(hash) ? "#" + hash : "#vendas")) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
    const title = view.querySelector("h1");
    if (Object.hasOwn(future, route)) {
      title.textContent = nav.querySelector('[aria-current="page"]').textContent.trim();
      document.getElementById("future-description").textContent = future[route];
    }
    document.title = title.textContent + " · Loja Silvia";
    if (mobile.matches) renderMenu(false);
    const target = sections.has(hash) ? document.getElementById(hash) : null;
    if (target && !target.closest("[hidden]")) {
      target.scrollIntoView();
      target.tabIndex = -1;
    } else if (focus || changed) window.scrollTo(0, 0);
    if (focus) (target && !target.closest("[hidden]") ? target : title).focus({ preventScroll: true });
  }

  document.querySelector(".skip-link").addEventListener("click", event => {
    event.preventDefault();
    document.getElementById("conteudo").focus();
  });
  toggle.addEventListener("click", () => {
    const opening = toggle.getAttribute("aria-expanded") !== "true";
    if (!mobile.matches) compact = !opening;
    renderMenu(opening);
    if (mobile.matches && opening) nav.querySelector('[aria-current="page"]')?.focus();
  });
  nav.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !mobile.matches) return;
    renderMenu(false);
    toggle.focus();
  });
  document.addEventListener("click", event => {
    if (mobile.matches && !event.target.closest(".sidebar")) renderMenu(false);
    const link = event.target.closest("a[href^='#']");
    if (!link || !link.hash || link.hash !== location.hash || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    renderRoute(true);
  });
  mobile.addEventListener("change", () => renderMenu());
  window.addEventListener("hashchange", () => renderRoute(true));
  renderMenu();
  renderRoute();
})();
