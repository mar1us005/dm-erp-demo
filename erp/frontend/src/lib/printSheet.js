import { printHtml } from "./printDirect.js";
/* Foaia tiparita a unei liste sau a unui raport: antet cu firma, titlul, data tiparirii si cate randuri sunt;
   tabel cu numarul randului, sumele la dreapta si adunate jos, foaia culcata cand coloanele sunt multe,
   antetul tabelului repetat pe fiecare pagina si numarul paginii jos. Textul celulelor se scapa: nu devine HTML. */
import { shownDate } from "./dateText.js";

let company = "";

/** Numele firmei din antetul foilor tiparite (il pune spatiul de lucru cand stie firma). */
export const setPrintCompany = (name) => { company = name || ""; };

const MONEY = /^-?\d{1,3}([.\s\u00a0]\d{3})*(,\d+)?$|^-?\d+,\d+$/;
const DATE = /^\d{2}\.\d{2}\.\d{4}( \d{2}:\d{2})?$/;
const CODE = /^\d{6,}$/;

const amount = (text) => Number(String(text).replace(/[.\s\u00a0]/g, "").replace(",", "."));
const shownAmount = (value) => value.toLocaleString("ro-MD", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function kindOf(values) {
  const filled = values.map((v) => String(v ?? "").trim()).filter((v) => v && v !== "—");
  if (!filled.length) return "text";
  if (filled.every((v) => DATE.test(v))) return "date";
  if (filled.every((v) => CODE.test(v))) return "code";
  // Sumele au zecimale; un numar intreg singur (cantitate) se aliniaza tot la dreapta, dar nu se aduna.
  if (filled.every((v) => MONEY.test(v))) return filled.some((v) => v.includes(",")) ? "money" : "number";
  return "text";
}

/** Ce se tipareste: coloanele cu felul lor, randurile, totalul sumelor si asezarea foii. */
export function sheetModel(title, cells) {
  const [head = [], ...rows] = cells;
  const columns = head.map((name, index) => ({ name, kind: kindOf(rows.map((row) => row[index])) }));
  const sums = columns.map((column, index) => (column.kind === "money"
    ? rows.reduce((total, row) => total + (MONEY.test(String(row[index] ?? "").trim()) ? amount(String(row[index]).trim()) : 0), 0)
    : null));
  const hasSums = sums.some((sum) => sum !== null);
  const totals = hasSums && rows.length > 1
    ? sums.map((sum, index) => (sum === null ? (index === 0 ? "Total" : "") : shownAmount(sum)))
    : null;
  if (totals && sums[0] !== null) totals[0] = `Total ${totals[0]}`;
  return {
    title, columns, rows, totals,
    count: `${rows.length} ${rows.length === 1 ? "rând" : "rânduri"}`,
    landscape: columns.length > 8,
  };
}

const STYLE = (landscape) => `
@page { size: A4 ${landscape ? "landscape" : "portrait"}; margin: 12mm 11mm 14mm; }
@page { @bottom-right { content: "Pagina " counter(page) " din " counter(pages); font: 8.5px system-ui, sans-serif; color: #666; } }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; padding: 14px; font: 10.5px/1.35 system-ui, "Segoe UI", sans-serif; color: #1c1d22; background: #fff; }
@media print { body { padding: 0; } }
header { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; padding-bottom: 8px; margin-bottom: 10px; border-bottom: 2px solid #1c1d22; }
.company { font-size: 10px; color: #555; margin: 0 0 2px; }
h1 { font-size: 17px; line-height: 1.2; margin: 0; font-weight: 650; }
.meta { text-align: right; font-size: 9.5px; color: #555; white-space: nowrap; }
.meta b { display: block; font-size: 11px; color: #1c1d22; font-weight: 600; }
table { width: 100%; border-collapse: collapse; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
th { text-align: left; font-weight: 600; font-size: 9.5px; color: #444; padding: 5px 6px; border-bottom: 1px solid #1c1d22; vertical-align: bottom; }
td { padding: 4px 6px; border-bottom: 1px solid #e3e3e8; vertical-align: top; }
tbody tr:nth-child(even) td { background: #f6f6f8; }
.n { color: #888; width: 1%; text-align: right; white-space: nowrap; }
.money, .number { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.date, .code { white-space: nowrap; font-variant-numeric: tabular-nums; }
tfoot td { font-weight: 650; border-top: 1.5px solid #1c1d22; border-bottom: 0; background: none; padding-top: 6px; }
`;

const now = () => {
  const at = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  return `${shownDate(`${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}`)}, ${pad(at.getHours())}:${pad(at.getMinutes())}`;
};

const escape = (text) => String(text ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

/** Foaia listei, ca pagina HTML intreaga (textul e scapat: vine din celulele tabelului). */
export function sheetHtml(title, cells) {
  const sheet = sheetModel(title, cells);
  const cell = (tag, text, kind) => `<${tag}${kind ? ` class="${kind}"` : ""}>${escape(text)}</${tag}>`;
  const head = `<tr>${cell("th", "Nr.", "n")}${sheet.columns.map((column) => cell("th", column.name, column.kind)).join("")}</tr>`;
  const rows = sheet.rows.map((row, index) => `<tr>${cell("td", String(index + 1), "n")}${sheet.columns.map((column, at) => cell("td", row[at] ?? "", column.kind)).join("")}</tr>`).join("");
  const foot = sheet.totals ? `<tfoot><tr>${cell("td", "", "n")}${sheet.columns.map((column, at) => cell("td", sheet.totals[at], column.kind)).join("")}</tr></tfoot>` : "";
  return `<!doctype html><html lang="ro"><head><meta charset="utf-8"><title>${escape(title)}</title><style>${STYLE(sheet.landscape)}</style></head><body>`
    + `<header><div>${company ? `<p class="company">${escape(company)}</p>` : ""}<h1>${escape(title)}</h1></div>`
    + `<div class="meta"><b>${escape(sheet.count)}</b><span>Tipărit la ${escape(now())}</span></div></header>`
    + `<table><thead>${head}</thead><tbody>${rows}</tbody>${foot}</table></body></html>`;
}

/** Tipareste lista direct: se deschide imediat fereastra de tipar a browserului. */
export function printSheet(title, cells) {
  return printHtml(sheetHtml(title, cells));
}
