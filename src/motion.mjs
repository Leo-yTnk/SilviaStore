export const duration = Object.freeze({
  instant: 80, micro: 120, fast: 180, standard: 250, layout: 350, transition: 450, complex: 550, stagger: 25
});
export const easing = Object.freeze({ smooth: "cubic-bezier(.25, .65, .3, 1)", snappy: "cubic-bezier(.16, 1, .3, 1)" });
export const springs = Object.freeze({
  smooth: Object.freeze({ stiffness: 220, damping: 30 }),
  snappy: Object.freeze({ stiffness: 420, damping: 34 }),
  bouncy: Object.freeze({ stiffness: 310, damping: 21 })
});

const preference = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)");
const active = new Set();
const effects = new WeakMap();
export const allowsMotion = () => !preference?.matches && !globalThis.document?.hidden &&
  !globalThis.document?.documentElement.hasAttribute("data-motion-off");

export function settleMotion() {
  for (const stop of [...active]) stop();
}
preference?.addEventListener?.("change", event => { if (event.matches) settleMotion(); });
globalThis.document?.addEventListener("visibilitychange", () => { if (document.hidden) settleMotion(); });

// The anchored query can only style descendants of the picker.
globalThis.document?.addEventListener("animationstart", event => {
  if (event.animationName !== "silvia-select-position" || !event.target.matches("select.silvia-select:open")) return;

  const select = event.target;
  const option = select.options[0];
  const opensAbove = option &&
    getComputedStyle(option).getPropertyValue("--silvia-select-picker-above").trim() === "1";
  select.toggleAttribute("data-picker-above", Boolean(opensAbove));
});
export function play(node, frames, options = {}, finish = () => {}) {
  effects.get(node)?.();
  if (!allowsMotion() || !node.animate || !node.isConnected) {
    finish();
    return;
  }
  const animation = node.animate(frames, { duration: duration.standard, easing: easing.snappy, ...options });
  const stop = () => {
    if (effects.get(node) !== stop) return;
    active.delete(stop);
    effects.delete(node);
    animation.cancel();
    finish();
  };
  effects.set(node, stop);
  active.add(stop);
  animation.finished.then(stop, stop);
  return stop;
}

export function reveal(node, direction = 0) {
  play(node, [{ opacity: .76, transform: direction ? "translateY(" + direction * 4 + "px)" : "none" },
    { opacity: 1, transform: "none" }], { duration: duration.fast });
}

export function interpolate(from, to, draw, time = duration.fast) {
  if (!allowsMotion() || from === to) {
    draw(to);
    return () => {};
  }
  const start = performance.now();
  let frame;
  const stop = (settle = true) => {
    active.delete(stop);
    cancelAnimationFrame(frame);
    if (settle) draw(to);
  };
  const tick = now => {
    const t = Math.min(1, Math.max(0, (now - start) / time));
    if (t === 1) return stop();
    draw(from + (to - from) * (1 - (1 - t) ** 3));
    frame = requestAnimationFrame(tick);
  };
  active.add(stop);
  draw(from);
  frame = requestAnimationFrame(tick);
  return stop;
}

// Unit mass, underdamped/critical/overdamped solutions. Redirects reuse the sampled velocity.
export function springState(position, velocity, target, elapsed, { stiffness, damping }) {
  const x = position - target;
  const a = damping / 2;
  const discriminant = stiffness - a * a;
  if (Math.abs(discriminant) < 1e-8) {
    const b = velocity + a * x;
    const decay = Math.exp(-a * elapsed);
    const current = x + b * elapsed;
    return { position: target + decay * current, velocity: decay * (b - a * current) };
  }
  if (discriminant > 0) {
    const w = Math.sqrt(discriminant);
    const b = (velocity + a * x) / w;
    const decay = Math.exp(-a * elapsed);
    const cos = Math.cos(w * elapsed), sin = Math.sin(w * elapsed);
    const current = x * cos + b * sin;
    return { position: target + decay * current, velocity: decay * (w * (b * cos - x * sin) - a * current) };
  }
  const slow = -stiffness / (a + Math.sqrt(-discriminant));
  const fast = -a - Math.sqrt(-discriminant);
  const first = (velocity - fast * x) / (slow - fast);
  const second = x - first;
  const p = first * Math.exp(slow * elapsed), q = second * Math.exp(fast * elapsed);
  return { position: target + p + q, velocity: slow * p + fast * q };
}

export function createSpring(draw, initial = 0) {
  let position = initial, velocity = 0, target = initial, frame;
  const stop = () => {
    active.delete(stop);
    cancelAnimationFrame(frame);
    position = target;
    velocity = 0;
    draw(position);
  };
  return (destination, options = springs.snappy) => {
    cancelAnimationFrame(frame);
    target = destination;
    if (!allowsMotion() || options.reduced) return stop();
    const { stiffness = 420, damping = 34, precision = .1, speed = 1, initialVelocity = velocity } = options;
    const started = performance.now();
    const origin = position;
    active.add(stop);
    const tick = now => {
      const sample = springState(origin, initialVelocity / speed, target,
        Math.max(0, now - started) * speed / 1000, { stiffness, damping });
      position = sample.position;
      velocity = sample.velocity * speed;
      if (Math.abs(position - target) <= precision && Math.abs(velocity) <= precision * 10) return stop();
      draw(position);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
  };
}

export function setBusy(status, message, busy = false) {
  status.textContent = message;
  if (busy) {
    const spinner = document.createElement("span");
    spinner.className = "motion-busy";
    spinner.setAttribute("aria-hidden", "true");
    status.prepend(spinner);
  }
}

const folds = new WeakMap();
export function installFolds() {
  document.addEventListener("click", event => {
    const summary = event.target.closest("summary");
    const details = summary?.parentElement;
    if (event.defaultPrevented || details?.localName !== "details" || summary !== details.firstElementChild ||
        details.hasAttribute("name") || event.target.closest("a, button, input") || !details.animate) return;
    const running = folds.get(details);
    if (!allowsMotion() && !running) return;
    event.preventDefault();
    const opening = running ? !running.opening : !details.open;
    const start = details.getBoundingClientRect().height;
    if (running) {
      folds.delete(details);
      running.stop?.();
    }
    const body = details.querySelector(":scope > .motion-fold-body") ?? document.createElement("div");
    if (!body.parentNode) {
      body.className = "motion-fold-body";
      while (summary.nextSibling) body.append(summary.nextSibling);
      details.append(body);
    }
    if (!opening && body.contains(document.activeElement)) summary.focus();
    body.inert = !opening;
    summary.setAttribute("aria-expanded", String(opening));
    details.open = true;
    details.classList.toggle("motion-fold-closing", !opening);

    const end = opening ? details.getBoundingClientRect().height : details.getBoundingClientRect().height - body.getBoundingClientRect().height;
    details.classList.add("motion-fold-running");
    const operation = { opening };
    folds.set(details, operation);
    operation.stop = play(details, [{ height: start + "px" }, { height: end + "px" }],
      { duration: duration.layout, easing: easing.smooth }, () => {
        if (folds.get(details) !== operation) return;
        folds.delete(details);
        details.open = opening;
        body.inert = false;
        summary.removeAttribute("aria-expanded");
        details.classList.remove("motion-fold-running", "motion-fold-closing");
      });
  });
}
