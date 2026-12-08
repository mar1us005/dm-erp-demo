import React, { useState } from "react";
import { useReport } from "../../components/Report.jsx";
import { useList } from "../../hooks/useList.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { productActions, qty, useStockFilters } from "./StockReport.jsx";

const ALERTS = [
  ["over_30", "Peste 30 de zile", "old"],
  ["slow", "Stoc greu, peste 1 an", "slow"],
  ["dead", "Stoc mort, peste 2 ani", "dead"],
];
const tone = (days) => (days > 730 ? "age dead" : days > 365 ? "age slow" : days > 30 ? "age old" : "age fresh");

/* Vechimea stocului: cat sta marfa in depozit, pe intervale, cu alertele din cerinte. */
export function AgingReport() {
  const refs = useRefs();
  const [text, setText] = useState("");
  const filters = useStockFilters("aging");
  const { rows: data, error } = useList(`/api/reports/aging/?${filters.params}`, refs.version);
  const buckets = data.buckets ?? [];
  const totals = data.totals ?? {};
  const needle = text.trim().toLowerCase();
  const rows = (data.products ?? []).filter((row) => !needle || `${row.product_code} ${row.product_name}`.toLowerCase().includes(needle));
  const report = useReport({
    name: "aging", title: "Vechimea stocului", rows, find: text, rowKey: (row) => row.product,
    open: (row) => refs.actions.productCard({ id: row.product, name: row.product_name }),
    extra: productActions(refs, {}),
    empty: "Nu este marfă pe stoc.",
    columns: [
      { key: "product_code", title: "Cod" },
      { key: "product_name", title: "Produs" },
      { key: "qty", title: "Cantitate", num: true, format: qty, total: true, value: (row) => Number(row.qty) },
      { key: "value", title: "Valoare", num: true, total: true, value: (row) => Number(row.value) },
      { key: "oldest_days", title: "Cel mai vechi", num: true, cell: (row) => <span className={tone(row.oldest_days)}>{row.oldest_days} zile</span> },
      ...buckets.map((name) => ({
        key: `b-${name}`, title: name === "0-30" ? "0–30 zile" : name.replace("-", "–"), num: true, format: (value) => (value ? qty(value) : ""),
        value: (row) => Number(row.buckets[name]), total: true,
      })),
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        {filters.bar}
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută cod sau produs" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="alert-cards">
        {ALERTS.map(([key, label, kind]) => (
          <div key={key} className={`alert-card ${kind}`}>
            <span>{label}</span>
            <strong>{money(totals[key]?.value)} <small>lei</small></strong>
            <span className="muted">{qty(totals[key]?.qty)} bucăți</span>
          </div>
        ))}
        <div className="alert-card">
          <span>Tot stocul</span>
          <strong>{money(totals.all?.value)} <small>lei</small></strong>
          <span className="muted">{qty(totals.all?.qty)} bucăți</span>
        </div>
      </div>
      {report.view}
      <footer className="totals"><span>{report.rows.length} produse</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}
