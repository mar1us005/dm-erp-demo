import { DateInput } from "./DateInput.jsx";
import React, { useMemo, useState } from "react";
import { ContextMenu } from "./ContextMenu.jsx";
import { PERIODS, periodOf } from "../features/documents/journalView.js";
import { money } from "../lib/format.js";
import { useRemembered } from "../lib/listPrefs.js";
import { useSorted } from "../lib/sort.js";
import { toCsvFile } from "../lib/tableMenu.js";
import { workDate } from "../lib/workDate.js";
import { Mark, printTable, useRowList } from "./RowList.jsx";
import { SortHeader } from "./SortHeader.jsx";
import { save, tableCells } from "./TableMenu.jsx";

/** Perioada unui raport: butoanele rapide si cele doua date, tinute minte pe cont. */
export function usePeriod(name, initial = "month") {
  const [preset, setPreset] = useRemembered(name, "preset", initial);
  const [custom, setCustom] = useRemembered(name, "period", periodOf(initial, workDate()));
  const [from, to] = preset === "custom" ? custom : periodOf(preset, workDate());
  const set = (next) => { setCustom(next); setPreset("custom"); };
  const bar = (
    <>
      <div className="toggles" role="group" aria-label="Perioada">
        {PERIODS.map(([code, title]) => <button key={code} type="button" className="toggle" aria-pressed={preset === code} onClick={() => setPreset(code)}>{title}</button>)}
      </div>
      <label className="row">De la<DateInput value={from} onChange={(e) => e.target.value && set([e.target.value, to])} /></label>
      <label className="row">până la<DateInput value={to} onChange={(e) => e.target.value && set([from, e.target.value])} /></label>
    </>
  );
  return { from, to, bar, set, preset };
}

const valueOf = (column, row) => (column.value ? column.value(row) : row[column.key]);

/**
 * Tabelul unui raport, la fel in toate: sortare la clic pe antet, selectie si taste, clic dreapta cu copiere si tiparire,
 * coloane alese la clic dreapta pe antet, rand de total si butonul „Exportă” (tiparire, fisier pentru Excel).
 * columns: [{ key, title, num, value(row), cell(row), format(value), total, tone(row), hide, hint }].
 * Intoarce: view (tabelul), tools (butoanele), keys (pentru sectiune), menu, rows (dupa sortare).
 */
export function useReport({ name, title, rows, columns, rowKey = (row) => row.id, open, extra, empty = "Nimic în perioada sau filtrele alese. Schimbă perioada ori șterge căutarea.", find = "", sort = "", className = "" }) {
  const shown = columns.filter((column) => !column.hide);
  const keyed = useMemo(() => rows.map((row, index) => ({ ...row, id: rowKey(row, index) })), [rows]);  
  const pick = (row, key) => { const column = columns.find((item) => item.key === key); return column ? valueOf(column, row) : row[key]; };
  const table = useSorted(keyed, sort, pick, name);
  const list = useRowList({ rows: table.rows, name, title, open, extra });
  const format = (column, value) => (column.format ?? money)(value);
  const total = (column) => (typeof column.total === "function" ? column.total(table.rows) : table.rows.reduce((sum, row) => sum + Number(valueOf(column, row) || 0), 0));
  const cells = () => { const node = list.area.ref.current?.querySelector("table"); return node ? tableCells(node) : []; };
  const view = (
    <div className="scroll fill row-list" {...list.area}>
      <table className={className || undefined}>
        <thead>
          <tr>
            {shown.map((column) => (
              <SortHeader key={column.key} name={column.key} sort={table.sort} onSort={table.toggle} className={column.num ? "num" : ""}>
                <span title={column.hint}>{column.title}</span>
              </SortHeader>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row) => (
            <tr key={row.id} {...list.row(row)}>
              {shown.map((column) => {
                const value = valueOf(column, row);
                const body = column.cell ? column.cell(row) : column.num ? (value === null || value === undefined || value === "" ? "—" : format(column, value))
                  : value === null || value === undefined || value === "" ? "—" : <Mark text={value} find={find} />;
                return <td key={column.key} className={[column.num && "num", column.tone?.(row)].filter(Boolean).join(" ") || undefined}>{body}</td>;
              })}
            </tr>
          ))}
          {!table.rows.length && <tr><td colSpan={shown.length} className="muted empty-row">{empty}</td></tr>}
        </tbody>
        {table.rows.length > 1 && shown.some((column) => column.total) && (
          <tfoot>
            <tr>
              {shown.map((column, index) => (
                <td key={column.key} className={column.num ? "num" : undefined}>{column.total ? format(column, total(column)) : index === 0 ? "Total" : ""}</td>
              ))}
            </tr>
          </tfoot>
        )}
      </table>
    </div>
  );
  // Tiparirea si fisierul pentru Excel stau sub un singur buton: bara raportului nu se mai rupe pe doua randuri.
  const [exportAt, setExportAt] = useState(null);
  const tools = (
    <>
      <button
        type="button" aria-haspopup="menu" title="Tipărește sau salvează ca fișier pentru Excel"
        onClick={(event) => { const box = event.currentTarget.getBoundingClientRect(); setExportAt({ x: box.left, y: box.bottom + 4 }); }}
      >Exportă ▾</button>
      {exportAt && (
        <ContextMenu
          x={exportAt.x} y={exportAt.y} onClose={() => setExportAt(null)}
          items={[
            { label: "Tipărește", onSelect: () => printTable(title, cells()) },
            { label: "Salvează ca fișier (Excel)", onSelect: () => save(toCsvFile(cells())) },
          ]}
        />
      )}
    </>
  );
  return { view, tools, keys: list.keys, menu: list.menu, rows: table.rows, hint: list.hint, chosen: list.chosen };
}

/** Bare simple, pentru cateva valori una langa alta (vanzari pe luni). Fara axe: cifra sta deasupra barei. */
export function Bars({ rows, label = "Grafic" }) {
  const top = Math.max(1, ...rows.map((row) => Math.abs(Number(row.value) || 0)));
  return (
    <div className="month-bars" role="img" aria-label={label}>
      {rows.map((row) => (
        <div key={row.label} className="month-col" title={`${row.label}: ${money(row.value)}`}>
          <span className="bar-value">{money(row.value)}</span>
          <span className={`month-bar ${Number(row.value) < 0 ? "negative" : ""}`} style={{ height: `${Math.max(2, (Math.abs(Number(row.value) || 0) / top) * 100)}%` }} />
          <span className="bar-label">{row.label}</span>
        </div>
      ))}
    </div>
  );
}
