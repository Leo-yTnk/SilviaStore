(() => {
  "use strict";

  const key = "silvia-theme";
  const root = document.documentElement;
  let light = false;
  try { light = localStorage.getItem(key) === "light"; } catch {}

  function applyTheme() {
    root.dataset.theme = light ? "light" : "dark";
    document.querySelector('meta[name="theme-color"]').content = light ? "#f4f5fa" : "#101116";
  }

  applyTheme();
  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.getElementById("theme-toggle");
    if (!toggle) return;
    toggle.setAttribute("aria-pressed", String(light));
    toggle.addEventListener("click", () => {
      light = !light;
      applyTheme();
      toggle.setAttribute("aria-pressed", String(light));
      try { localStorage.setItem(key, root.dataset.theme); } catch {}
    });
  });
})();
