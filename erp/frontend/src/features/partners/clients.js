import { dayOrDash as day } from "../../lib/dateText.js";
/* Regulile listei si ale fisei de parteneri, fara interfata, ca sa poata fi testate. */

/** Soldul din DM depaseste limita de credit a clientului. */
export function overLimit(partner) {
  return partner.credit_limit != null && Number(partner.credit_limit) > 0 && Number(partner.balance ?? 0) > Number(partner.credit_limit);
}

/* Filtrele listei de agenti: cei cu datorii catre noi si cei peste limita de credit. */
export function filterPartners(rows, { debt = false, over = false }) {
  return rows.filter((row) => (!debt || Number(row.balance ?? 0) > 0) && (!over || overLimit(row)));
}

/** Agentii de la care s-a mai cumparat vin primii in alegerea furnizorului; restul dupa ei, in ordine alfabetica. */
export function vendorsFirst(partners, usedIds) {
  const used = new Set(usedIds.filter((id) => id != null).map(String));
  return partners.filter((p) => !p.disabled).sort((a, b) => Number(used.has(String(b.id))) - Number(used.has(String(a.id))) || a.name.localeCompare(b.name, "ro"));
}

/** Alt partener cu acelasi cod fiscal: la un client nou se deschide cel existent, nu se face dublura. */
export function sameCode(rows, code, exceptId = null) {
  const clean = String(code ?? "").trim();
  if (!clean) return null;
  return rows.find((row) => row.id !== exceptId && String(row.fiscal_code ?? "").trim() === clean) ?? null;
}

/** Codul fiscal al unei firme din Moldova e complet la 13 cifre: atunci merita cautat la SFS. */
export function fullCode(code) {
  return /^\d{13}$/.test(String(code ?? "").trim());
}

/** Partenerii in care se poate uni o dublura: intai cei cu acelasi cod fiscal, apoi cei cu nume asemanator. */
export function mergeTargets(rows, duplicate) {
  const others = rows.filter((row) => row.id !== duplicate.id && !row.disabled);
  const code = String(duplicate.fiscal_code ?? "").trim();
  const start = duplicate.name.trim().toLowerCase().slice(0, 6);
  const rank = (row) => (code && String(row.fiscal_code ?? "").trim() === code ? 0 : start && row.name.toLowerCase().startsWith(start) ? 1 : 2);
  return [...others].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name, "ro"));
}

/* Cifrele din capul paginii partenerului: eticheta, valoarea si culoarea fiecareia. */
export function cardTiles(card, money) {
  const balance = Number(card.balance);
  const overdue = Number(card.overdue ?? 0);
  const used = card.limit_used;
  return [
    { label: balance >= 0 ? "Ne datorează" : "Îi datorăm", value: money(Math.abs(balance)), tone: balance > 0 ? "old" : "" },
    { label: "Întârziat", value: overdue > 0 ? money(overdue) : "—", note: overdue > 0 ? `de ${card.overdue_days} ${card.overdue_days === 1 ? "zi" : "zile"}` : "nimic scadent", tone: overdue > 0 ? "dead" : "" },
    { label: "Limită de credit", value: card.credit_limit ? money(card.credit_limit) : "—", note: used == null ? "fără limită" : `folosită ${used}%`, tone: used != null && used > 100 ? "dead" : "" },
    { label: "Vânzări în 12 luni", value: money(card.sales_12m ?? 0), note: `ultima: ${day(card.last_sale)}` },
    { label: "Grila de preț", value: card.price_list || "Retail" },
  ];
}

/** Avertizarea din fereastra facturii: ce trebuie stiut despre client inainte de a-i vinde. */
export function clientWarning(summary, money) {
  if (!summary) return null;
  const parts = [];
  const [balance, overdue] = [Number(summary.balance ?? 0), Number(summary.overdue ?? 0)];
  if (overdue > 0) parts.push(`are ${money(overdue)} lei întârziați de ${summary.overdue_days} ${summary.overdue_days === 1 ? "zi" : "zile"}`);
  if (summary.limit_used != null && summary.limit_used >= 100) parts.push(`a folosit ${summary.limit_used}% din limita de credit`);
  else if (balance > 0 && !parts.length) return { tone: "info", text: `Clientul ne datorează ${money(balance)} lei.` };
  return parts.length ? { tone: "warn", text: `Clientul ${parts.join(" și ")}.` } : null;
}
