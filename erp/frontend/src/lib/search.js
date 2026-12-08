/* Cautarea din toate listele: fara diacritice, cuvintele in orice ordine, o litera gresita sau doua inversate iertate,
   modelul scris lipit sau despartit (mf3010 = MF 3010), codul scris pe scurt (2538 = PRO.002538), tastatura ramasa
   pe rusa (ыфьыгтп = samsung) si sinonimele (carcasa = case = корпус). Rezultatele vin ordonate dupa potrivire:
   codul exact, apoi inceputul de cuvant, apoi textul cuprins, apoi greselile. */

/** Textul fara diacritice, cu litere mici; fiecare litera ramane pe locul ei (pentru evidentiere). */
export function fold(text) {
  return [...String(text ?? "")].map((ch) => (ch.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase() || ch)[0]).join("");
}

const compact = (text) => text.replace(/[^a-z0-9Ѐ-ӿ]+/g, "");
const tokensOf = (text) => text.split(/[^a-z0-9Ѐ-ӿ]+/).filter(Boolean);

/* Tastatura: aceeasi tasta in rusa si in engleza. */
const RU = "йцукенгшщзхъфывапролджэячсмитьбю";
const EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,.";
const RU_TO_EN = new Map([...RU].map((ch, i) => [ch, EN[i]]));
const EN_TO_RU = new Map([...EN].map((ch, i) => [ch, RU[i]]));
const switchLayout = (word) => {
  const map = /[Ѐ-ӿ]/.test(word) ? RU_TO_EN : EN_TO_RU;
  return [...word].map((ch) => map.get(ch) ?? ch).join("");
};

/* Acelasi lucru, scris altfel: romana, engleza, rusa. */
const SYNONYMS = [
  ["carcasa", "case", "корпус", "korpus"],
  ["imprimanta", "printer", "mfd", "принтер", "мфу", "multifunctional"],
  ["monitor", "монитор", "display", "ecran"],
  ["laptop", "notebook", "ноутбук"],
  ["mouse", "мышь", "mous"],
  ["tastatura", "keyboard", "клавиатура"],
  ["casti", "headphones", "headset", "наушники"],
  ["cablu", "cable", "кабель"],
  ["incarcator", "charger", "зарядное", "adaptor", "adapter"],
  ["sursa", "psu", "power supply", "блок"],
  ["placa video", "videocard", "gpu", "видеокарта"],
  ["memorie", "ram", "dimm", "sodimm", "память"],
  ["procesor", "cpu", "процессор"],
  ["disc", "hdd", "ssd", "диск"],
  ["boxe", "speakers", "колонки"],
  ["camera", "webcam", "камера"],
  ["router", "маршрутизатор", "ruter"],
  ["acumulator", "baterie", "battery", "аккумулятор"],
];
const synonymsOf = (word) => SYNONYMS.filter((group) => group.includes(word)).flat().filter((other) => other !== word);

/** Distanta dintre doua cuvinte: litere schimbate, lipsa, in plus sau doua vecine inversate (Damerau). */
export function distance(a, b, limit = 2) {
  if (Math.abs(a.length - b.length) > limit) return limit + 1;
  const rows = [Array.from({ length: b.length + 1 }, (_, j) => j)];
  for (let i = 1; i <= a.length; i += 1) {
    rows[i] = [i];
    let best = i;
    for (let j = 1; j <= b.length; j += 1) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      let value = Math.min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) value = Math.min(value, rows[i - 2][j - 2] + 1);
      rows[i][j] = value;
      best = Math.min(best, value);
    }
    if (best > limit) return limit + 1;
  }
  return rows[a.length][b.length];
}

/* Indexul unui rand, calculat o data pe rand si pe campuri. */
const cache = new WeakMap();
function indexOf(row, fields) {
  const key = fields.join("|");
  let byFields = cache.get(row);
  if (!byFields) { byFields = new Map(); cache.set(row, byFields); }
  let index = byFields.get(key);
  if (!index) {
    const text = fold(fields.map((field) => row[field] ?? "").join(" "));
    const codes = ["code", "barcode"].filter((field) => fields.includes(field) && row[field]).map((field) => compact(fold(row[field])));
    index = { text, tokens: tokensOf(text), compact: compact(text), codes };
    byFields.set(key, index);
  }
  return index;
}

/* Cat de bine se potriveste un cuvant cautat cu randul; 0 = deloc. */
function wordScore(index, word, depth = 0) {
  const short = compact(word);
  if (!short) return 0;
  if (index.codes.includes(short)) return 100;
  // Codul scris pe scurt: „2538” sau „pro.2538” pentru PRO.002538 (zerourile din fata lipsesc).
  const code = short.match(/^([a-z]*)0*(\d+)$/);
  if (code && index.codes.some((value) => new RegExp(`^${code[1]}0*${code[2]}$`).test(value))) return 60;
  if (index.tokens.some((token) => token.startsWith(word))) return index.tokens[0]?.startsWith(word) ? 25 : 20;
  if (index.text.includes(word)) return 10;
  if (short.length >= 3 && index.compact.includes(short)) return 8;
  if (depth === 0) {
    for (const other of synonymsOf(word)) if (index.text.includes(other)) return 8;
    const switched = switchLayout(word);
    if (switched !== word) {
      const viaLayout = wordScore(index, switched, 1);
      if (viaLayout) return Math.max(1, viaLayout - 2);
    }
  }
  if (word.length >= 4 && !/^\d+$/.test(word)) {
    const limit = word.length >= 8 ? 2 : 1;
    if (index.tokens.some((token) => distance(word, token, limit) <= limit)) return 3;
  }
  return 0;
}

const NUMBER = /^\d+(?:[.,]\d+)?$/;
const toNumber = (text) => Number(String(text).replace(/\.(?=\d{3}\b)/g, "").replace(",", "."));

/** Textul cautat, cu pretul („sub 3000”, „peste 500”) si stocul („in stoc”) scoase din cuvinte. */
export function parseQuery(text) {
  const parts = fold(text).split(/\s+/).filter(Boolean);
  const out = { words: [], max: null, min: null, stock: false };
  for (let i = 0; i < parts.length; i += 1) {
    const part = parts[i];
    const next = parts[i + 1];
    const after = parts[i + 2];
    if ((part === "sub" || part === "max" || part === "<" || part === "<=") && next && NUMBER.test(next)) { out.max = toNumber(next); i += 1; }
    else if (part === "pana" && next === "la" && after && NUMBER.test(after)) { out.max = toNumber(after); i += 2; }
    else if ((part === "peste" || part === "min" || part === ">" || part === ">=") && next && NUMBER.test(next)) { out.min = toNumber(next); i += 1; }
    else if (/^[<>]=?\d/.test(part)) { const value = toNumber(part.replace(/^[<>]=?/, "")); if (part.startsWith("<")) out.max = value; else out.min = value; }
    else if ((part === "in" || part === "cu" || part === "pe") && next === "stoc") { out.stock = true; i += 1; }
    else out.words.push(part);
  }
  return out;
}

/**
 * Randurile care se potrivesc, cele mai bune primele (la egalitate raman in ordinea lor).
 * extra.priceOf / extra.stockOf: cand lista are pret si stoc, „sub 3000” si „in stoc” devin filtre.
 */
export function rankRows(rows, text, fields, extra = {}) {
  const query = extra.priceOf || extra.stockOf ? parseQuery(text) : { words: fold(text).split(/\s+/).filter(Boolean), max: null, min: null, stock: false };
  if (!extra.priceOf) { query.max = null; query.min = null; }
  if (!extra.stockOf) query.stock = false;
  if (!query.words.length && query.max == null && query.min == null && !query.stock) return rows;
  const found = [];
  rows.forEach((row, order) => {
    if (query.max != null || query.min != null) {
      const price = Number(extra.priceOf(row));
      if (!price || (query.max != null && price > query.max) || (query.min != null && price < query.min)) return;
    }
    if (query.stock && !(Number(extra.stockOf(row)) > 0)) return;
    const index = indexOf(row, fields);
    let score = 0;
    for (const word of query.words) {
      const one = wordScore(index, word);
      if (!one) return;
      score += one;
    }
    found.push({ row, score, order });
  });
  return found.sort((a, b) => b.score - a.score || a.order - b.order).map((item) => item.row);
}

export const searchRows = rankRows;

/** Bucatile textului de evidentiat: [{text, hit}], dupa cuvintele cautate gasite exact (fara diacritice). */
export function marks(text, query) {
  const source = String(text ?? "");
  const folded = fold(source);
  const hits = new Array(source.length).fill(false);
  // Doar cuvintele cautate: „sub 3000” si „in stoc” sunt filtre, nu text de evidentiat.
  for (const word of parseQuery(query).words.filter((item) => item.length >= 2)) {
    let at = folded.indexOf(word);
    while (at >= 0) { for (let i = at; i < at + word.length; i += 1) hits[i] = true; at = folded.indexOf(word, at + word.length); }
  }
  const parts = [];
  for (let i = 0; i < source.length; i += 1) {
    if (parts.length && parts[parts.length - 1].hit === hits[i]) parts[parts.length - 1].text += source[i];
    else parts.push({ text: source[i], hit: hits[i] });
  }
  return parts;
}
