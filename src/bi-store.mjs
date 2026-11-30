import { profiles } from "./imports.mjs";

const key = "silviastore.bi.v2";
const local = location.origin === "http://127.0.0.1:4173";
const initial = () => ({ batches: [], goals: {}, weekdays: null });
let state = initial();
let durable = false;

function restore() {
  const value = localStorage.getItem(key);
  if (!value) return false;
  const restored = JSON.parse(value);
  if (!Array.isArray(restored.batches) || !restored.goals ||
      restored.batches.some(batch => !Object.hasOwn(profiles, batch.kind) || !Array.isArray(batch.records))) {
    throw new Error("Dados salvos em formato incompatível.");
  }
  state = restored;
  durable = true;
  return true;
}

if (local) {
  if (navigator.locks) {
    try { restore(); } catch { /* Keep the current session usable if storage is unavailable. */ }
  }
}

export const store = {
  get state() { return state; },
  get durable() { return durable; },
  get canPersist() { return local && !!navigator.locks; },
  async change(transform) {
    const update = () => {
      if (durable && !restore()) {
        state = initial();
        durable = false;
        document.dispatchEvent(new Event("bi-updated"));
        throw new Error("A cópia local foi removida em outra aba.");
      }
      const next = transform(state);
      if (durable) localStorage.setItem(key, JSON.stringify(next));
      state = next;
      document.dispatchEvent(new Event("bi-updated"));
    };
    if (durable) await navigator.locks.request(key, update);
    else update();
  },
  async setDurable(enabled) {
    if (!this.canPersist) return;
    await navigator.locks.request(key, () => {
      if (enabled) {
        if (localStorage.getItem(key)) throw new Error("Outra aba já ativou a persistência. Reabra esta página para carregar os dados salvos.");
        localStorage.setItem(key, JSON.stringify(state));
      } else localStorage.removeItem(key);
      durable = enabled;
      document.dispatchEvent(new Event("bi-updated"));
    });
  },
  data() {
    const records = Object.fromEntries(Object.keys(profiles).map(kind => [kind, []]));
    for (const batch of state.batches) if (!batch.reversed) {
      for (const row of batch.records) records[batch.kind].push(row);
    }
    return records;
  }
};

if (local) addEventListener("storage", event => {
  if (event.key !== key || !durable) return;
  if (!event.newValue) {
    state = initial();
    durable = false;
  } else {
    try { restore(); } catch { return; }
  }
  document.dispatchEvent(new Event("bi-updated"));
});
