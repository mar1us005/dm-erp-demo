/* Regulile jurnalului de documente, fara interfata: perioada rapida, starea, totalurile. */

export const PERIODS = [["today", "Azi"], ["week", "Săptămâna"], ["month", "Luna"], ["quarter", "Trimestrul"], ["year", "Anul"]];
export const STATES = [["", "Toate"], ["draft", "Ciorne"], ["warehouse", "La depozit"], ["posted", "Înregistrate"], ["unpaid", "Neplătite"]];

const iso = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

/** Capetele unei perioade rapide in jurul zilei date (AAAA-LL-ZZ). Saptamana incepe luni. */
export function periodOf(code, day) {
  const [year, month, date] = day.split("-").map(Number);
  const at = new Date(year, month - 1, date);
  if (code === "today") return [day, day];
  if (code === "week") {
    const monday = new Date(year, month - 1, date - ((at.getDay() + 6) % 7));
    return [iso(monday), iso(new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6))];
  }
  if (code === "month") return [iso(new Date(year, month - 1, 1)), iso(new Date(year, month, 0))];
  if (code === "year") return [`${year}-01-01`, `${year}-12-31`];
  const first = Math.floor((month - 1) / 3) * 3;
  return [iso(new Date(year, first, 1)), iso(new Date(year, first + 3, 0))];
}

/** Perioada de aceeasi lungime, chiar inaintea celei date: pentru comparatia „fata de perioada dinainte”. */
export function previousPeriod(from, to) {
  const at = (day) => { const [y, m, d] = day.split("-").map(Number); return new Date(y, m - 1, d); };
  const days = Math.round((at(to) - at(from)) / 86400000) + 1;
  const end = at(from);
  end.setDate(end.getDate() - 1);
  const start = new Date(end.getFullYear(), end.getMonth(), end.getDate() - days + 1);
  return [iso(start), iso(end)];
}

/** Documentul e in starea ceruta? Ciorna trimisa la depozit e aparte; neplatite sunt doar facturile inregistrate. */
export function inState(row, code) {
  if (code === "draft") return row.status === "draft" && !row.flow;
  if (code === "warehouse") return row.status === "draft" && Boolean(row.flow);
  if (code === "posted") return row.status === "posted";
  // Neplatita = a ramas ceva de incasat din ea; o factura acoperita de un avans al clientului nu mai e datorata.
  if (code === "unpaid") return row.status === "posted" && row.doc_type === "invoice" && !row.paid && (row.owed == null || Number(row.owed) > 0);
  return true;
}

export function stateCounts(rows) {
  return Object.fromEntries(STATES.map(([code]) => [code, rows.filter((row) => inState(row, code)).length]));
}

/** Cate documente si ce suma are fiecare tip, cele mai mari sume intai. */
export function totalsByType(rows, titleOf) {
  const groups = new Map();
  for (const row of rows) {
    const group = groups.get(row.doc_type) ?? { code: row.doc_type, title: titleOf(row.doc_type) ?? row.doc_type, count: 0, total: 0 };
    group.count += 1;
    group.total = Math.round((group.total + Number(row.total || 0)) * 100) / 100;
    groups.set(row.doc_type, group);
  }
  return [...groups.values()].sort((a, b) => b.total - a.total);
}

const COMMON = ["Deschide", "Copiază", "Șterge"];

/** Meniul documentului fara actiunile pe care le pune lista insasi (Deschide, Copiaza ca nou, Sterge). */
export function withoutCommon(items) {
  const kept = items.filter((item) => item === "-" || !COMMON.includes(item.label));
  return kept.filter((item, index) => item !== "-" || (index > 0 && index < kept.length - 1 && kept[index - 1] !== "-" && kept.slice(index + 1).some((next) => next !== "-")));
}
