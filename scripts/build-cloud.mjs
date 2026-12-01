import { cp, mkdir, readFile, rm, writeFile } from "node:fs/promises";

const root = new URL("../", import.meta.url);
const dist = new URL("dist/", root);
await rm(dist, { recursive: true, force: true });
await mkdir(dist, { recursive: true });

const assets = [
  "login.html",
  "src/theme.js", "src/shell.js", "src/sales.js", "src/login.js", "src/account.js",
  "src/csv.mjs", "src/imports.mjs", "src/bi-store.mjs", "src/metrics.mjs", "src/bi-ui.mjs",
  "src/data-view.mjs", "src/goals-view.mjs", "src/diagnosis-contract.mjs", "src/diagnosis-view.mjs", "src/dashboard.mjs",
  "src/motion.mjs", "styles/motion.css", "styles/select.css",
  "styles/bi.css", "styles/system.css", "styles/fonts.css", "styles/sales.css", "styles/login.css",
  "assets/fonts/inter-latin.woff2", "assets/fonts/inter-tight-latin.woff2",
  "assets/fonts/inter-OFL.txt", "assets/fonts/inter-tight-OFL.txt"
];

for (const file of assets) {
  const target = new URL(file, dist);
  await mkdir(new URL(".", target), { recursive: true });
  await cp(new URL(file, root), target);
}
const home = await readFile(new URL("index.html", root), "utf8");
await writeFile(new URL("index.html", dist),
  home.replace("<head>", '<head>\n  <meta name="silvia-runtime" content="cloudflare">'));
