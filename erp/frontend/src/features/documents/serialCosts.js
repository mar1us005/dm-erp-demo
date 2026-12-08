/* Costul pe fiecare serie: la intrare (fiecare bucata cu costul ei) si la reevaluare (costul nou).
   Costurile stau pe rand ca {serie: "cost"}; seriile raman textul obisnuit, cate una pe rand. */
import { cleanSerial, parseSerials } from "../../lib/format.js";

const filled = (value) => value !== undefined && value !== null && String(value).trim() !== "";
const round4 = (value) => String(Math.round(value * 10000) / 10000);

/** Costurile venite de la server (o lista pereche cu seriile) devin {serie: "cost"}. */
export function costsFrom(numbers, costs) {
  const result = {};
  (numbers ?? []).forEach((number, index) => {
    const cost = costs?.[index];
    if (filled(cost)) result[number] = String(Number(cost));
  });
  return result;
}

export const hasCosts = (serials, costs) => parseSerials(serials ?? "").some((number) => filled(costs?.[number]));

/** Ce pleaca la server: cate un cost pentru fiecare serie (null = pretul randului), sau nimic daca nu e niciun cost. */
export function costsBody(serials, costs) {
  if (!hasCosts(serials, costs)) return undefined;
  return parseSerials(serials ?? "").map((number) => (filled(costs[number]) ? String(costs[number]) : null));
}

/** Pretul randului cu cost pe serii: media costurilor; seriile fara cost iau pretul de acum, ca pe server. */
export function averagePrice(serials, costs, price) {
  const numbers = parseSerials(serials ?? "");
  if (!numbers.length || !hasCosts(serials, costs)) return price;
  const total = numbers.reduce((sum, number) => sum + Number(filled(costs[number]) ? costs[number] : price || 0), 0);
  return round4(total / numbers.length);
}

/** Cand pornesti costul pe serie, fiecare serie primeste pretul randului; ce era scris ramane. */
export function prefill(serials, costs, price) {
  const result = { ...costs };
  for (const number of parseSerials(serials ?? "")) if (!filled(result[number])) result[number] = String(Number(price) || 0);
  return result;
}

const amount = (text) => {
  const value = String(text ?? "").replace(/\s+/g, "").replace(",", ".");
  return value === "" || Number.isNaN(Number(value)) ? "" : value;
};

/** Doua coloane lipite din Excel (serie TAB cost). Fara TAB nu e pereche: se lipesc doar seriile. */
export function pastedPairs(text) {
  if (!String(text).includes("\t")) return null;
  return String(text).split(/\r?\n/).map((row) => row.split("\t")).filter(([number]) => cleanSerial(number))
    .map(([number, cost]) => [cleanSerial(number), amount(cost)]);
}

/** Seria scanata se adauga la sfarsit, daca nu e deja; intoarce si locul ei. */
export function addSerial(serials, number) {
  const numbers = parseSerials(serials ?? "");
  const clean = cleanSerial(number);
  const at = numbers.indexOf(clean);
  if (at >= 0) return { serials: numbers.join("\n"), index: at };
  return { serials: [...numbers, clean].join("\n"), index: numbers.length };
}

/** La reevaluare: costul nou = costul de acum plus (sau minus) o suma, pe toate seriile care au cost; nu sub zero. */
export function plusAll(serials, current, plus) {
  const result = {};
  for (const number of parseSerials(serials ?? "")) {
    if (filled(current?.[number])) result[number] = round4(Math.max(0, Number(current[number]) + (Number(plus) || 0)));
  }
  return result;
}
