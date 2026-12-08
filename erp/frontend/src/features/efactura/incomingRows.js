/* Regulile ferestrei „Factura primită”, fara interfata, ca sa poata fi testate. */

/** Intrarea care rezolva factura: intrarea de marfa creata din ea sau intrarea pe care e cheltuiala (transport, vama). */
export const handled = (row) => row.receipt || row.cost_of || null;

const HINTS = { transport: "transport", customs: "vamă", other: "altă cheltuială" };

/** Ce scrie in coloana „Intrare”: creata, cheltuiala legata, pare cheltuiala (transport, vama) sau de creat. */
export function receiptState(row) {
  if (row.receipt) return "Creată";
  if (row.cost_of) return "Cheltuială pe intrare";
  if (row.cost_hint) return `Pare cheltuială: ${HINTS[row.cost_hint] ?? HINTS.other}`;
  return "De creat";
}

/**
 * Randurile facturii cu produsul lor si starea potrivirii:
 * chosen (ales de om acum), known (recunoscut de DM), proposed (propus, de confirmat), none (de ales).
 * match = raspunsul serverului pe randuri; picked = {rand: produs} ales de om; confirmed = randurile propuse acceptate.
 */
export function incomingRows(lines, match, picked, confirmed) {
  const found = new Map((match?.lines ?? []).map((row) => [row.line, row]));
  return lines.map((line) => {
    const guess = found.get(line.id);
    // Produsele apropiate si ciorna produsului nou raman pe rand orice ar alege omul: se poate razgandi.
    const more = { candidates: guess?.candidates ?? [], draft: guess?.draft ?? null };
    if (picked[line.id]) return { line, product: Number(picked[line.id]), state: "chosen", reason: "ales acum", ...more };
    if (guess?.state === "known") return { line, product: guess.product, state: "known", reason: guess.reason, ...more };
    if (guess?.state === "proposed") {
      return confirmed.has(line.id)
        ? { line, product: guess.product, state: "chosen", reason: "propunere confirmată", ...more }
        : { line, product: guess.product, state: "proposed", reason: guess.reason, ...more };
    }
    return { line, product: null, state: "none", reason: "", ...more };
  });
}

/** Cate randuri sunt gata, cate asteapta confirmarea si cate nu au produs. */
export function tally(rows) {
  const count = (states) => rows.filter((row) => states.includes(row.state)).length;
  return { ready: count(["known", "chosen"]), proposed: count(["proposed"]), missing: count(["none"]) };
}

export function tallyText(rows) {
  const { ready, proposed, missing } = tally(rows);
  const parts = [`${ready} ${ready === 1 ? "recunoscut" : "recunoscute"}`];
  if (proposed) parts.push(`${proposed} ${proposed === 1 ? "propus, de confirmat" : "propuse, de confirmat"}`);
  if (missing) parts.push(`${missing} de ales`);
  return parts.join(" · ");
}

/** Ce pleaca la crearea intrarii: produsul fiecarui rand; null daca vreun rand nu e inca hotarat. */
export function receiptMapping(rows) {
  if (rows.some((row) => !row.product || row.state === "proposed")) return null;
  return Object.fromEntries(rows.map((row) => [row.line.id, row.product]));
}

const EAN = /^\d{8}$|^\d{12,14}$/;

/**
 * Fisa produsului nou, completata din randul facturii. draft = ciorna facuta de server in stilul nomenclatorului
 * (denumire cu felul produsului in fata, grupa produselor apropiate, unitatea noastra, produs sau serviciu); fara ea
 * raman denumirea si unitatea din factura. Codul furnizorului devine cod de bare doar daca arata ca unul.
 */
export function productFromLine(line, draft = null) {
  const code = String(line.code ?? "").trim();
  const base = { name: cleanName(line.name), unit: String(line.unit ?? "").trim(), vat_rate: String(Number(line.vat_rate)), ...(EAN.test(code) ? { barcode: code } : {}) };
  if (!draft) return base;
  return {
    ...base, name: draft.name, unit: draft.unit, group: draft.group ?? null, kind: draft.kind, tracks_serials: draft.tracks_serials,
    warranty_months: draft.warranty_months ?? null,
  };
}

/** Denumirea din factura, curatata: fara spatii duble si fara spatii inaintea virgulei. */
export function cleanName(name) {
  return String(name ?? "").replace(/\s+/g, " ").replace(/\s+([,;.])/g, "$1").trim();
}

/**
 * Cuvintele de pus in cautarea din nomenclator: primele trei din denumire, apoi doua, apoi unul, pana cand cautarea
 * gaseste macar un produs. Asa fereastra nu se deschide goala cand furnizorul scrie altfel decat noi.
 */
export function searchHint(name, products = []) {
  const all = cleanName(name).split(" ").filter((word) => word.length > 1);
  const texts = products.map((product) => `${product.code ?? ""} ${product.name ?? ""}`.toLowerCase());
  for (let count = Math.min(3, all.length); count > 0; count -= 1) {
    const tried = all.slice(0, count).map((word) => word.toLowerCase());
    if (!texts.length || texts.some((text) => tried.every((word) => text.includes(word)))) return all.slice(0, count).join(" ");
  }
  return "";
}

const ORDER = { none: 0, proposed: 1, chosen: 2, known: 3 };

/** Rândurile care cer o hotărâre stau primele (fără produs, apoi propuse); fiecare își păstrează numărul din factură. */
export function attentionFirst(rows) {
  return rows.map((row, index) => ({ ...row, number: index + 1 })).sort((a, b) => ORDER[a.state] - ORDER[b.state] || a.number - b.number);
}

const wordsOf = (text) => new Set(String(text ?? "").toLowerCase().split(/[^\p{L}\p{N}]+/u).filter((word) => word.length > 1));

/** Denumirea tăiată în bucăți, cu cele pe care le are și cealaltă denumire marcate: ochiul vede imediat ce se potrivește. */
export function sharedParts(text, other) {
  const known = wordsOf(other);
  return String(text ?? "").split(/([^\p{L}\p{N}]+)/u).filter((part) => part !== "")
    .map((part) => ({ text: part, shared: known.has(part.toLowerCase()) }));
}

/** Fișa unui serviciu (transport, livrare, instalare) făcută din rândul facturii: nu intră în stoc, fără serii și garanție. */
export function serviceFromLine(line, draft = null) {
  return { ...productFromLine(line, draft), kind: "service", tracks_serials: false, warranty_months: null, group: null };
}
