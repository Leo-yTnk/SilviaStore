import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { catalog } from "../src/motion-catalog.mjs";
import { duration, springState, springs } from "../src/motion.mjs";

test("molas preservam posição e velocidade ao redirecionar e convergem para o novo alvo", () => {
  for (const preset of Object.values(springs)) {
    const sample = springState(0, 0, 100, .12, preset);
    const redirect = springState(sample.position, sample.velocity, -30, 0, preset);
    assert.ok(Math.abs(redirect.position - sample.position) < 1e-9);
    assert.ok(Math.abs(redirect.velocity - sample.velocity) < 1e-9);
    const settled = springState(redirect.position, redirect.velocity, -30, 2, preset);
    assert.ok(Math.abs(settled.position + 30) < .01);
    assert.ok(Math.abs(settled.velocity) < .01);
  }
  const criticallyDamped = springState(10, 0, 0, 1, { stiffness: 100, damping: 20 });
  assert.ok(criticallyDamped.position > 0 && criticallyDamped.position < .01);
  const overdamped = springState(10, 0, 0, 1, { stiffness: 100, damping: 30 });
  assert.ok(overdamped.position > criticallyDamped.position && overdamped.position < 1);
});

test("catálogo preserva os 124 IDs e CSS usa as mesmas durações do módulo", async () => {
  assert.equal(catalog.length, 124);
  assert.equal(new Set(catalog.map(entry => entry.id)).size, 124);
  assert.deepEqual(catalog.map(entry => Number(entry.id.slice(1))), Array.from({ length: 124 }, (_, i) => i + 1));
  const css = await readFile(new URL("../styles/motion.css", import.meta.url), "utf8");
  for (const [token, ms] of Object.entries(duration)) {
    const name = { standard: "duration-state", layout: "duration-structure", stagger: "stagger-step" }[token] ?? "duration-" + token;
    assert.match(css, new RegExp("--motion-" + name + ": " + ms + "ms;"));
  }
});
