import { DateInput } from "../../components/DateInput.jsx";
import React, { useState } from "react";
import { useReport } from "../../components/Report.jsx";
import { useList } from "../../hooks/useList.js";
import { canSee } from "../../layout/menus.js";
import { today } from "../../lib/format.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { useRefs } from "../../state/refs.js";
import { realWarehouses } from "../setup/Warehouses.jsx";
import { shownDate } from "../../lib/dateText.js";

export const qty = (value) => Number(value ?? 0).toLocaleString("ro-MD", { maximumFractionDigits: 3 });

/** Filtrele comune rapoartelor de marfa: depozitul si grupa de produse. */
export function useStockFilters(name) {
  const refs = useRefs();
  const [warehouse, setWarehouse] = useRemembered(name, "warehouse", "");
  const [group, setGroup] = useRemembered(name, "group", "");
  const groups = useList("/api/product-groups/").rows;
  const params = new URLSearchParams();
  if (warehouse) params.set("warehouse", warehouse);
  if (group) params.set("group", group);
  const bar = (
    <>
      <select aria-label="Depozit" value={warehouse} onChange={(e) => setWarehouse(e.target.value)}>
        <option value="">Toate depozitele</option>
        {realWarehouses(refs.warehouses).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
      </select>
      <select aria-label="Grupă" value={group} onChange={(e) => setGroup(e.target.value)}>
        <option value="">Toate grupele</option>
        {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
      </select>
    </>
  );
  return { params, bar };
}

/** Ce se face cu un produs dintr-un raport: fisa lui si documentele in care apare. */
export function productActions(refs, period) {
  return (row) => [
    { label: "Documentele produsului", onSelect: () => refs.actions.journalFor({ item: row.product_code, title: `Documente: ${row.product_name}`, ...period }) },
  ];
}

/* Stare depozit: ce marfa este, pe depozite, la o data. */
export function StockReport() {
  const refs = useRefs();
  const [at, setAt] = useState(today());
  const [text, setText] = useState("");
  const [only, setOnly] = useRemembered("stock", "only", "");
  const filters = useStockFilters("stock");
  const { rows: all, error } = useList(`/api/stock/?at=${at}&${filters.params}`, refs.version);
  const showsCost = canSee(refs.me, "products");
  const needle = text.trim().toLowerCase();
  const rows = all.filter((row) => (!needle || `${row.product_code} ${row.product_name}`.toLowerCase().includes(needle)) && (only !== "minus" || Number(row.qty) < 0));
  const report = useReport({
    name: "stock", title: `Stare depozit la ${shownDate(at)}`, rows, find: text, sort: "product_name",
    rowKey: (row) => `${row.product}-${row.warehouse_name}`,
    open: (row) => refs.actions.productCard({ id: row.product, name: row.product_name }),
    extra: productActions(refs, { from: `${at.slice(0, 4)}-01-01`, to: at }),
    empty: all.length ? "Nimic pentru căutarea aceasta." : "Nu există stoc la această dată.",
    columns: [
      { key: "product_code", title: "Cod" },
      { key: "product_name", title: "Produs" },
      { key: "warehouse_name", title: "Depozit" },
      { key: "qty", title: "Cantitate", num: true, format: qty, total: true, value: (row) => Number(row.qty), tone: (row) => (Number(row.qty) < 0 ? "negative" : "") },
      { key: "value", title: "Valoare", num: true, total: true, hide: !showsCost, value: (row) => Number(row.value) },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        <label className="row">La data<DateInput value={at} onChange={(e) => e.target.value && setAt(e.target.value)} /></label>
        {filters.bar}
        <button type="button" className="toggle" aria-pressed={only === "minus"} onClick={() => setOnly(only === "minus" ? "" : "minus")}>Doar pe minus</button>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută cod sau produs" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {report.view}
      <footer className="totals"><span>{report.rows.length} poziții</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}
