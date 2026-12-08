/* Dublurile după denumire: același produs sau agent scris a doua oară. E doar o avertizare; sucursalele unui agent
   au pe drept aceeași denumire, deci salvarea nu se oprește. */

const FORMS = /\b(s\.?\s?r\.?\s?l\.?|s\.?\s?a\.?|s\.?\s?c\.?|i\.?\s?i\.?|i\.?\s?m\.?|i\.?\s?c\.?\s?s\.?)(?=\s|$)/g;

const plain = (text) => String(text ?? "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
  .replace(/["'„”“«».,()]/g, " ").replace(FORMS, " ").replace(/\s+/g, " ").trim();

export const sameName = (first, second) => plain(first).length > 2 && plain(first) === plain(second);

/** Rândurile cu aceeași denumire ca textul scris; isSelf scoate rândul care tocmai se modifică. */
export function twins(name, rows, isSelf = () => false) {
  if (plain(name).length < 3) return [];
  return (rows ?? []).filter((row) => !isSelf(row) && sameName(name, row.name)).slice(0, 3);
}
