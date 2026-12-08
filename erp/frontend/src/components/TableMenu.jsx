import React, { useCallback, useEffect, useState } from "react";
import { buttonLabel, copyText, rowMenuItems } from "../lib/tableMenu.js";
import { ContextMenu } from "./ContextMenu.jsx";

const text = (node) => (node?.innerText ?? node?.textContent ?? "").replace(/\s+/g, " ").trim();
// Coloana cu butonul „⋯” nu are date.
const cellsOf = (row) => [...row.children].filter((cell) => !cell.classList.contains("more-cell")).map(text);

/** Antetul si randurile unui tabel, ca text. */
export function tableCells(table) {
  const head = table.tHead ? [...table.tHead.rows].slice(-1).map(cellsOf) : [];
  const body = [...table.tBodies].flatMap((part) => [...part.rows]).filter((line) => line.cells.length > 1).map(cellsOf);
  const foot = table.tFoot ? [...table.tFoot.rows].map(cellsOf) : [];
  return [...head, ...body, ...foot];
}

/* Daca randul se deschide la dublu clic, meniul ofera „Deschide”. React tine proprietatile pe elementul din pagina. */
function opener(row) {
  const key = Object.keys(row).find((name) => name.startsWith("__reactProps"));
  const open = key && row[key]?.onDoubleClick;
  return typeof open === "function" ? () => row.dispatchEvent(new MouseEvent("dblclick", { bubbles: true })) : null;
}

export function describe(row, cell) {
  const table = row.closest("table");
  const buttons = [...row.querySelectorAll("button")].filter((button) => !button.disabled).map((button) => ({
    label: buttonLabel(text(button), button.getAttribute("aria-label"), button.title),
    danger: button.classList.contains("danger") || button.classList.contains("del"),
    run: () => button.click(),
  }));
  return { opens: opener(row), buttons, cell: cell ? text(cell) : "", cells: cellsOf(row), table: tableCells(table) };
}

export function save(content) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8" }));
  link.download = `tabel-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

/**
 * Clic dreapta pe orice rand de tabel: actiunile randului, copiere si salvare ca fisier.
 * Ecranele cu meniu propriu il pastreaza; in campurile de scris ramane meniul browserului (lipire, corectare).
 */
export function TableMenuHost() {
  const [menu, setMenu] = useState(null);
  const close = useCallback(() => setMenu(null), []);
  useEffect(() => {
    const open = (event) => {
      if (event.defaultPrevented || !(event.target instanceof Element)) return;
      if (event.target.closest("input, textarea, select, [contenteditable='true'], .context-menu")) return;
      const row = event.target.closest("tbody tr");
      if (!row || row.cells.length < 2) return;
      event.preventDefault();
      setMenu({ x: event.clientX, y: event.clientY, items: rowMenuItems(describe(row, event.target.closest("td, th")), { copy: copyText, save }) });
    };
    document.addEventListener("contextmenu", open);
    return () => document.removeEventListener("contextmenu", open);
  }, []);
  return menu ? <ContextMenu {...menu} onClose={close} /> : null;
}
