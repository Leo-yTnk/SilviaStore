import { execFile } from "node:child_process";
import { cp, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { isAbsolute, join, relative, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { promisify } from "node:util";

const chromium = process.argv[2] ?? process.env.MOTION_BROWSER_PATH;
if (!chromium) {
  console.error("Informe o executável de Chrome ou Edge e execute antes node scripts/build-cloud.mjs.");
  process.exit(1);
}

const run = promisify(execFile);
const root = new URL("../", import.meta.url);
const temporaryRoot = resolve(tmpdir());
const temp = await mkdtemp(join(temporaryRoot, "silvia-motion-"));
const localPath = relative(temporaryRoot, temp);
if (!localPath.startsWith("silvia-motion-") || isAbsolute(localPath)) throw new Error("Pasta temporária inválida.");

try {
  const fixture = join(temp, "app");
  await cp(new URL("dist/", root), fixture, { recursive: true });
  const script = await readFile(new URL("scripts/motion-browser-fixture.mjs", root), "utf8");
  const home = await readFile(join(fixture, "index.html"), "utf8");
  await writeFile(join(fixture, "motion-check.mjs"), script);
  await writeFile(join(fixture, "motion-check.html"), home.replace('<script src="src/account.js" defer></script>', "")
    .replace("</body>", '<script type="module" src="motion-check.mjs"></script></body>'));
  const page = pathToFileURL(join(fixture, "motion-check.html")).href;
  const modes = [
    ["desktop", "1440,960", false], ["tablet", "820,960", false], ["estreito", "520,900", false],
    ["estreito com movimento reduzido", "520,900", true]
  ];
  for (const [label, size, reduced] of modes) {
    const profile = await mkdtemp(join(temp, "profile-"));
    const args = ["--headless", "--disable-gpu", "--allow-file-access-from-files", "--virtual-time-budget=3500",
      "--window-size=" + size, "--user-data-dir=" + profile];
    if (process.env.MOTION_TEST_NO_SANDBOX === "1") args.push("--no-sandbox");
    if (reduced) args.push("--force-prefers-reduced-motion");
    const { stdout } = await run(chromium, [...args, "--dump-dom", page], { timeout: 22000, maxBuffer: 4 * 1024 * 1024 });
    const result = stdout.match(/<pre id="motion-check-result"[^>]*data-done="true"[^>]*>([^<]*)<\/pre>/);
    if (!result || /FAIL |EXCEPTION/.test(result[1])) {
      throw new Error(label + ": " + (result?.[1] ?? stdout.match(/<pre id="motion-check-result"[^>]*>([^<]*)/)?.[1] ?? "fixture não executada"));
    }
    console.log(label + " · " + result[1].split(" | ").length + " verificações");
    if (label === "desktop" && process.env.MOTION_SCREENSHOT_PATH) {
      await run(chromium, [...args, "--screenshot=" + resolve(process.env.MOTION_SCREENSHOT_PATH), page], { timeout: 22000 });
    }
  }
} finally {
  await rm(temp, { recursive: true, force: true, maxRetries: 4, retryDelay: 200 });
}
