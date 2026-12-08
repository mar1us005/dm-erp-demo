/* Tipurile de curs pe documente. „table” este raspunsul /api/rate-types/day/ pentru ziua documentului:
   tipurile vizibile, cursul fiecaruia pe valute, regulile de curs implicit si dilerii cu curs propriu. */

export const MANUAL = "manual";

/** Cursul unui tip pentru o valuta, ca numar; null daca tipul nu are curs in acea zi. */
export function rateOf(table, type, currency) {
  const value = table?.rates?.[currency]?.[type];
  return value == null || value === "" ? null : Number(value);
}

/**
 * Tipul de curs al unui document nou, la fel ca pe server: documentele unui diler iau cursul lui; altfel regula cea
 * mai apropiata (document cu contract, apoi doar document, apoi „toate documentele”). Preturile scrise in valuta
 * raman la maib „vinde” pana cand cineva le pune o regula a lor.
 */
export function defaultRateType(table, docType, partner, contractKind = "") {
  if (!table?.rules) return "bnm";
  if (partner && docType !== "price" && (table.dealers ?? []).some((id) => String(id) === String(partner))) return `dealer_${partner}`;
  let best = "bnm";
  let score = -1;
  for (const rule of table.rules) {
    if ((rule.doc_type && rule.doc_type !== docType) || (rule.contract && rule.contract !== contractKind)) continue;
    const points = (rule.doc_type ? 2 : 0) + (rule.contract ? 1 : 0);
    if (points > score) { best = rule.rate_type; score = points; }
  }
  if (docType === "price" && score < 2) return table.types?.some((type) => type.key === "maib_sell") ? "maib_sell" : best;
  return best;
}

/** Randurile listei „Tip curs”: fiecare tip vizibil cu cursul zilei; tipul ales ramane in lista chiar daca e ascuns. */
export function rateOptions(table, currency, chosen) {
  const rows = (table?.types ?? []).map((type) => {
    const rate = type.key === MANUAL ? null : rateOf(table, type.key, currency);
    return { key: type.key, name: type.name, short: type.short, rate, missing: type.key !== MANUAL && rate == null };
  });
  if (chosen && !rows.some((row) => row.key === chosen)) rows.unshift({ key: chosen, name: "Tip ascuns sau șters", short: "?", rate: null, missing: true });
  return rows;
}

export const rateLabel = (row) => (row.key === MANUAL ? row.name : `${row.name} · ${row.missing ? "fără curs" : row.rate.toFixed(4).replace(".", ",")}`);

/** Muta un rand cu o pozitie mai sus (-1) sau mai jos (+1). */
export function moveRow(rows, index, step) {
  const target = index + step;
  if (target < 0 || target >= rows.length) return rows;
  const next = [...rows];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}
