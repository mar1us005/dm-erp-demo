/* Regulile ecranului de cursuri, fara interfata, ca sa poata fi testate. */

/** Cursul scris ca in Moldova: virgula zecimala; fara valoare, o liniuta. */
export function rateText(value, digits = 2) {
  if (value == null || value === "") return "—";
  return Number(value).toLocaleString("ro-MD", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** Valoarea e cea mai buna a zilei pentru valuta si sensul ei. */
export function isBest(value, best) {
  return value != null && best != null && Number(value) === Number(best);
}

/** Ora ultimei citiri, scurt. */
export function readAt(value) {
  return value ? new Date(value).toLocaleString("ro-MD", { dateStyle: "short", timeStyle: "short" }) : "";
}
