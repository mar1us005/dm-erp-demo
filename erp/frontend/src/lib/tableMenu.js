/* Meniul de clic dreapta comun tuturor tabelelor: actiunile randului, copiere si salvare ca fisier.
   Ecranele care au meniul lor (jurnale, produse, randurile documentului) il pastreaza pe al lor. */

const RISKY = ["=", "+", "-", "@", String.fromCharCode(9), String.fromCharCode(13)];

/** Un text care incepe cu = + - sau @ ar fi citit de Excel ca formula; apostroful il lasa text. */
export function safeCell(value) {
  const text = String(value ?? "");
  return RISKY.includes(text[0]) ? `'${text}` : text;
}

/** Randuri pentru lipit in Excel: celulele despartite de Tab, fara sfarsituri de rand in interior. */
export function toTsv(rows) {
  return rows.map((row) => row.map((cell) => safeCell(String(cell ?? "").replace(/\s+/g, " ").trim())).join("\t")).join("\r\n");
}

/** Fisier CSV pe care Excel il deschide corect: UTF-8 cu semn la inceput, punct si virgula intre celule. */
export function toCsvFile(rows) {
  const cell = (value) => `"${safeCell(value).replaceAll('"', '""')}"`;
  return `${String.fromCharCode(0xfeff)}${rows.map((row) => row.map(cell).join(";")).join("\r\n")}`;
}

/** Numele unui buton asa cum il citeste omul: textul, altfel eticheta pentru cititoare de ecran sau indiciul. */
export function buttonLabel(text, ariaLabel, title) {
  return (text || "").replace(/\s+/g, " ").trim() || (ariaLabel || "").trim() || (title || "").trim();
}

/**
 * Ce apare in meniu pentru un rand. `row` descrie randul fara sa depinda de pagina:
 * { opens, buttons: [{ label, danger, run }], cell, cells, table: [[...]] }; `tools` face copierea si salvarea.
 */
export function rowMenuItems(row, tools) {
  const items = [];
  if (row.opens) items.push({ label: "Deschide", onSelect: row.opens });
  const seen = new Set(items.map((item) => item.label));
  for (const button of row.buttons) {
    if (!button.label || seen.has(button.label)) continue;
    seen.add(button.label);
    items.push({ label: button.label, danger: button.danger, onSelect: button.run });
  }
  if (items.length) items.push("-");
  return [...items, ...copyItems(row, tools)];
}

/** Copierea celulei, a randului si a tabelului; fara rand raman doar cele ale tabelului. */
export function copyItems(row, tools) {
  const items = [];
  if (row.cell) items.push({ label: "Copiază celula", onSelect: () => tools.copy(row.cell) });
  if (row.cells?.length) items.push({ label: "Copiază rândul", onSelect: () => tools.copy(toTsv([row.cells])) });
  if (row.table.length > 1) {
    items.push({ label: "Copiază tot tabelul", onSelect: () => tools.copy(toTsv(row.table)) });
    items.push({ label: "Salvează tabelul ca fișier", onSelect: () => tools.save(toCsvFile(row.table)) });
  }
  return items;
}

/** Pune textul in clipboard. Merge si pe adresa fara HTTPS, unde browserul nu da acces la clipboard. */
export function copyText(value) {
  const legacy = () => {
    const box = document.createElement("textarea");
    box.value = value;
    box.style.position = "fixed";
    box.style.opacity = "0";
    document.body.append(box);
    box.select();
    document.execCommand("copy");
    box.remove();
  };
  if (navigator.clipboard?.writeText) return navigator.clipboard.writeText(value).catch(legacy);
  return legacy();
}
