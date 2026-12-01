export const normalize = value => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase();
export const label = value => value.trim().replace(/\s+/g, " ");
export const dayMs = 86400000;
const dayFormat = new Intl.DateTimeFormat("pt-BR", {timeZone: "UTC", day: "2-digit", month: "2-digit", year: "numeric"});
export const formatDay = day => dayFormat.format(day * dayMs);
export function parseCSV(text, separator) {
  const rows = [];
  let row = [], field = "", quoted = false, closed = false;
  function finishField() {
    row.push(field);
    field = "";
    closed = false;
  }
  function finishRow() {
    finishField();
    if (row.some(value => value.trim())) rows.push(row);
    row = [];
  }
  for (let index = 0; index < text.length; index++) {
    const char = text[index];
    if (quoted) {
      if (char !== '"') field += char;
      else if (text[index + 1] === '"') { field += '"'; index++; }
      else { quoted = false; closed = true; }
    } else if (char === separator) {
      finishField();
    } else if (char === "\n" || char === "\r") {
      finishRow();
      if (char === "\r" && text[index + 1] === "\n") index++;
    } else if (closed) {
      if (char !== " " && char !== "\t") throw new Error("Há aspas fora do padrão no CSV.");
    } else if (char === '"' && !field.trim()) {
      field = "";
      quoted = true;
    } else {
      field += char;
    }
  }
  if (quoted) throw new Error("Há um campo com aspas sem fechamento no CSV.");
  finishRow();
  return rows;
}
export function cents(raw) {
  let value = raw.trim().replace(/^R\$\s*/i, "").trim();
  if (/^-?\d{1,3}(\.\d{3})+(,\d{1,2})?$/.test(value)) value = value.replace(/\./g, "");
  if (!/^-?\d+(?:[.,]\d{1,2})?$/.test(value)) return null;
  const [whole, decimal = ""] = value.replace(/^-/, "").split(/[.,]/);
  const result = (Number(whole) * 100 + Number(decimal.padEnd(2, "0"))) * (value.startsWith("-") ? -1 : 1);
  return Number.isSafeInteger(result) ? result : null;
}

export function calendarDay(raw) {
  const value = raw.trim();
  const brazil = /^(\d{2})\/(\d{2})\/(\d{4})(?=$|[ T])/.exec(value);
  const iso = /^(\d{4})-(\d{2})-(\d{2})(?=$|[ T])/.exec(value);
  if (!brazil && !iso) return null;
  const [year, month, day] = (brazil ? [brazil[3], brazil[2], brazil[1]] : iso.slice(1)).map(Number);
  const time = Date.UTC(year, month - 1, day);
  return new Date(time).getUTCDate() === day && new Date(time).getUTCMonth() === month - 1 ? time / dayMs : null;
}
export function decodeCSV(bytes) {
  if (bytes.byteLength >= 2 && [0xFEFF, 0xFFFE].includes(new DataView(bytes).getUint16(0))) {
    const bigEndian = new DataView(bytes).getUint16(0) === 0xFEFF;
    return new TextDecoder(bigEndian ? "utf-16be" : "utf-16le").decode(bytes);
  }
  try { return new TextDecoder("utf-8", { fatal: true }).decode(bytes); }
  catch { return new TextDecoder("windows-1252").decode(bytes); }
}
