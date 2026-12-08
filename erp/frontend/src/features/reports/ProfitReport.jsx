import React, { useEffect, useState } from "react";
import { Bars, usePeriod, useReport } from "../../components/Report.jsx";
import { useList } from "../../hooks/useList.js";
import { money } from "../../lib/format.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { useRefs } from "../../state/refs.js";
import { periodOf, previousPeriod } from "../documents/journalView.js";

const GROUPS = [["document", "Facturi"], ["product", "Produse"], ["pgroup", "Grupe"], ["partner", "Clienți"], ["month", "Luni"], ["seller", "Vânzători"]];

/** Cu cat s-a schimbat fata de perioada dinainte: „+12,5%”, „−3,0%” sau nimic cand nu e cu ce compara. */
export function change(now, before) {
  const [a, b] = [Number(now) || 0, Number(before) || 0];
  if (!b) return "";
  const percent = ((a - b) / Math.abs(b)) * 100;
  return `${percent >= 0 ? "+" : "−"}${Math.abs(percent).toFixed(1).replace(".", ",")}%`;
}

/* Vanzari si rentabilitate: vanzarile minus costul real al marfii vandute, pe facturi, produse, grupe, clienti, luni sau vanzatori. */
export function ProfitReport({ group: asked, asked: when }) {
  const refs = useRefs();
  const period = usePeriod("profit");
  const [group, setGroup] = useRemembered("profit", "group", "document");
  useEffect(() => { if (asked) setGroup(asked); }, [asked, when]);  
  const [text, setText] = useState("");
  const { rows: data, error } = useList(`/api/reports/profit/?date_from=${period.from}&date_to=${period.to}&group=${group}`, refs.version);
  const [before, until] = previousPeriod(period.from, period.to);
  const past = useList(`/api/reports/profit/?date_from=${before}&date_to=${until}&group=month`, refs.version).rows.totals ?? {};
  const totals = data.totals ?? {};
  const percent = Number(totals.revenue) ? (Number(totals.margin) / Number(totals.revenue)) * 100 : null;
  const needle = text.trim().toLowerCase();
  const rows = (data.rows ?? []).filter((row) => !needle || String(row.label).toLowerCase().includes(needle));
  const range = { from: period.from, to: period.to };
  const open = {
    document: (row) => refs.openSource(row.key),
    product: (row) => refs.actions.productCard({ id: row.key, name: row.label }),
    partner: (row) => row.key && refs.actions.clientCard({ id: row.key, name: row.label }),
  }[group];
  const documents = {
    product: (row) => ({ item: String(row.label).split(" ")[0], title: `Vânzări: ${row.label}` }),
    partner: (row) => (row.key ? { partner: row.key, title: `Facturi: ${row.label}` } : null),
    month: (row) => { const [from, to] = periodOf("month", `${row.key}-01`); return { title: `Facturi ${row.label}`, from, to }; },
  }[group];
  const report = useReport({
    name: `profit-${group}`, title: `Vânzări și rentabilitate, ${GROUPS.find(([key]) => key === group)?.[1].toLowerCase()}`, rows, find: text,
    rowKey: (row) => String(row.key), open,
    extra: (row) => {
      const start = documents?.(row);
      return start ? [{ label: "Arată facturile", onSelect: () => refs.actions.journalFor({ docType: "invoice", ...range, ...start }) }] : [];
    },
    empty: "Nicio vânzare în perioada aleasă.",
    columns: [
      { key: "label", title: GROUPS.find(([key]) => key === group)?.[1] },
      { key: "revenue", title: "Vânzări", num: true, total: true, value: (row) => Number(row.revenue) },
      { key: "cost", title: "Cost", num: true, total: true, value: (row) => Number(row.cost) },
      { key: "margin", title: "Marjă", num: true, total: true, value: (row) => Number(row.margin), tone: (row) => (Number(row.margin) < 0 ? "negative" : "") },
      { key: "percent", title: "%", num: true, value: (row) => (row.percent == null ? null : Number(row.percent)), format: (value) => `${value}%` },
    ],
  });
  const delta = (key) => { const text = change(totals[key], past[key]); return text ? <span className="muted">{text} față de perioada dinainte</span> : null; };
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        {period.bar}
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      <div className="toggles" role="group" aria-label="Grupare">
        {GROUPS.map(([key, label]) => <button key={key} type="button" className="toggle" aria-pressed={group === key} onClick={() => setGroup(key)}>{label}</button>)}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="alert-cards">
        <div className="alert-card"><span>Vânzări</span><strong>{money(totals.revenue)} <small>lei</small></strong>{delta("revenue")}</div>
        <div className="alert-card"><span>Costul mărfii</span><strong>{money(totals.cost)} <small>lei</small></strong>{delta("cost")}</div>
        <div className="alert-card ok"><span>Marjă brută{percent == null ? "" : ` · ${percent.toFixed(1)}%`}</span><strong>{money(totals.margin)} <small>lei</small></strong>{delta("margin")}</div>
      </div>
      {group === "month" && rows.length > 1 && <Bars label="Vânzări pe luni" rows={[...rows].sort((a, b) => String(a.key).localeCompare(String(b.key))).map((row) => ({ label: row.label, value: row.revenue }))} />}
      {report.view}
      <footer className="totals"><span>{report.rows.length} rânduri</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}
