import { catalog } from "./motion-catalog.mjs";
import { createSpring, installFolds, play, settleMotion, springs } from "./motion.mjs";

installFolds();
const $ = id => document.getElementById("lab-" + id);
const root = document.documentElement;
const balls = Object.entries(springs).map(([name, preset]) => {
  const title = document.createElement("div");
  title.textContent = name[0].toUpperCase() + name.slice(1);
  const track = document.createElement("div");
  track.className = "lab-track";
  const dot = document.createElement("span");
  dot.className = "lab-dot";
  track.append(dot);
  $("tracks").append(title, track);
  return { preset, update: createSpring(position => { dot.style.left = position + "%"; }, 12) };
});

let destination = 12;
let repeated = [];
function move(target) {
  destination = target;
  for (const { preset, update } of balls) update(target, {
    ...preset, speed: Number($("speed").value), damping: preset.damping * Number($("damping").value),
    reduced: $("reduced").checked
  });
}
function onAction(id, action) {
  $(id).addEventListener("click", () => {
    repeated.forEach(clearTimeout);
    repeated = [];
    action();
  });
}
onAction("play", () => move(destination === 79 ? 12 : 79));
onAction("reverse", () => move(destination > 45 ? 12 : 79));
onAction("redirect", () => move(destination === 47 ? 64 : 47));
onAction("repeat", () => {
  move(79);
  repeated = [12, 63, 33, 79].map((point, i) => setTimeout(() => move(point), 55 * (i + 1)));
});
$("reduced").addEventListener("change", () => {
  root.toggleAttribute("data-motion-off", $("reduced").checked);
  if ($("reduced").checked) settleMotion();
  move(destination);
});
$("light").addEventListener("change", () => { root.dataset.theme = $("light").checked ? "light" : "dark"; });

const entries = new Map(catalog.map(item => [item.id, item]));
function describe() {
  const item = entries.get($("select").value);
  $("purpose").textContent = item?.purpose ?? "Nenhuma animação encontrada.";
  $("context").textContent = item ? [item.state, item.component, item.preset, item.note].filter(Boolean).join(" · ") : "";
  $("preview").disabled = !item;
}
function options() {
  const previous = $("select").value;
  const query = $("search").value.trim().toLowerCase();
  $("select").replaceChildren(...catalog.filter(item => (item.id + " " + item.name).toLowerCase().includes(query))
    .map(item => new Option(item.id + " · " + item.name, item.id)));
  if ([...$("select").options].some(option => option.value === previous)) $("select").value = previous;
  describe();
}
$("search").addEventListener("input", options);
$("select").addEventListener("change", describe);
const samples = {
  A: { opacity: .68, translate: "0 8px" }, B: { scale: .96 }, C: { opacity: .7, scale: .97 },
  D: { opacity: .4, translate: "-16px 0" }, E: { scale: ".45 1" }, F: { translate: "0 16px" },
  G: { opacity: .55 }, H: { opacity: .4 }, I: { opacity: .45, translate: "0 8px" }, J: { opacity: .62 }
};
$("preview").addEventListener("click", () => {
  const group = $("select").value[0];
  play($("example"), [samples[group], { opacity: 1, translate: "0 0", scale: 1 }],
    { duration: Number($("duration").value) / Number($("speed").value) });
});
options();
