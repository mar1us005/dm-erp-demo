import React, { useEffect, useState } from "react";
import { Mark, useRowList } from "../../components/RowList.jsx";
import { SortHeader } from "../../components/SortHeader.jsx";
import { useList } from "../../hooks/useList.js";
import { when } from "../../lib/device.js";
import { useSorted } from "../../lib/sort.js";
import { canSee } from "../../layout/menus.js";
import { useRefs } from "../../state/refs.js";
import { dayOrDash as day } from "../../lib/dateText.js";


/* Listele care vin din 1C la sincronizare: in DM doar se aleg, nu se modifica. */
export const REF_TABS = [
  ["units", "Unități de măsură", "/api/units/", [["code", "Cod"], ["name", "Denumire"]]],
  ["vat", "Cote TVA", "/api/vat-rates/", [["code", "Cod"], ["name", "Denumire"], ["rate", "Cota, %"]]],
  ["currencies", "Valute", "/api/currencies/", [["code", "Cod"], ["name", "Denumire"], ["rate", "Curs, lei"]]],
  ["banks", "Bănci", "/api/banks/", [["name", "Denumire"], ["bic", "Cod bancă"], ["swift", "SWIFT"], ["address", "Adresă"]]],
];

/** Cursul BNM al zilei langa fiecare valuta. In 1C codul e un numar, iar denumirea e „USD” sau „Lei”, deci se cauta in ambele. */
export function withRates(currencies, rates) {
  const known = rates?.rates ?? {};
  return currencies.map((item) => {
    const names = [item.code, item.name].map((value) => String(value ?? "").trim().toUpperCase());
    if (names.some((name) => name === "MDL" || name === "LEI")) return { ...item, rate: "1" };
    const iso = names.find((name) => name in known);
    return { ...item, rate: iso ? known[iso] : "" };
  });
}

/* Listele din 1C intr-o singura fereastra, cu o fila pentru fiecare. */
export function RefLists({ list: asked = "units", asked: when_ }) {
  const refs = useRefs();
  const [code, setCode] = useState(asked);
  useEffect(() => { setCode(asked); }, [asked, when_]);
  const [text, setText] = useState("");
  const [, title, url, columns] = REF_TABS.find(([key]) => key === code) ?? REF_TABS[0];
  const list = useList(url);
  const rates = useList(code === "currencies" ? "/api/rates/" : null).rows;
  const company = refs?.companies?.[0]?.id;
  const sync = useList(company && canSee(refs.me, "sync1c") ? `/api/sync1c/products/?company=${company}` : null).rows;
  const all = code === "currencies" ? withRates(list.rows, rates) : list.rows;
  const needle = text.trim().toLowerCase();
  const filtered = needle ? all.filter((row) => columns.some(([key]) => String(row[key] ?? "").toLowerCase().includes(needle))) : all;
  const table = useSorted(filtered, columns[0][0], undefined, `ref-${code}`);
  const keysList = useRowList({ rows: table.rows, name: `ref-${code}`, title });
  return (
    <section className="content full" onKeyDown={keysList.keys}>
      <nav className="doc-tabs" aria-label="Liste din 1C">
        {REF_TABS.map(([key, name]) => <button key={key} type="button" className={code === key ? "active" : ""} onClick={() => { setText(""); setCode(key); }}>{name}</button>)}
      </nav>
      <div className="tools">
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder={`Caută în ${title.toLowerCase()}`} value={text} onChange={(e) => setText(e.target.value)} />
        <span className="muted">
          {code === "currencies" && rates?.date ? `${rates.source === "maib" ? "Cursul maib (vinde)" : "Cursul BNM"} din ${day(rates.date)}` : ""}
          {code !== "currencies" && sync?.checked_at ? `Verificat cu 1C: ${when(sync.checked_at)}` : ""}
        </span>
      </div>
      {list.error && <p className="error" role="alert">{list.error}</p>}
      <div className="scroll fill row-list" {...keysList.area}>
        <table>
          <thead><tr>{columns.map(([key, name]) => <SortHeader key={key} name={key} sort={table.sort} onSort={table.toggle}>{name}</SortHeader>)}</tr></thead>
          <tbody>
            {table.rows.map((row) => <tr key={row.id} {...keysList.row(row)}>{columns.map(([key]) => <td key={key}>{row[key] ? <Mark text={row[key]} find={text} /> : "—"}</td>)}</tr>)}
            {!table.rows.length && <tr><td colSpan={columns.length} className="muted">Nimic de afișat.</td></tr>}
          </tbody>
        </table>
      </div>
      <footer className="totals"><span>{table.rows.length} rânduri</span></footer>
      {keysList.menu}
    </section>
  );
}
