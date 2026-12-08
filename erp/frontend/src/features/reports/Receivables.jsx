import React, { useState } from "react";
import { useReport } from "../../components/Report.jsx";
import { useList } from "../../hooks/useList.js";
import { money } from "../../lib/format.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { useRefs } from "../../state/refs.js";

const amount = (value) => (Number(value) ? money(value) : "—");

/** Rapoarte → De încasat: facturile neplătite, pe client și pe vechimea întârzierii. Dublu clic deschide pagina clientului. */
export function Receivables() {
  const refs = useRefs();
  const [lateOnly, setLateOnly] = useRemembered("receivables", "late", false);
  const [text, setText] = useState("");
  const { rows: data, error } = useList("/api/reports/receivables/", refs.version);
  const all = data?.rows ?? [];
  const rows = all.filter((row) => (!lateOnly || Number(row.overdue) > 0) && row.name.toLowerCase().includes(text.trim().toLowerCase()));
  const report = useReport({
    name: "receivables", title: "De încasat", rows, find: text, rowKey: (row) => row.partner,
    open: (row) => refs.actions.clientCard({ id: row.partner, name: row.name }),
    extra: (row) => [
      { label: "Facturile neplătite", onSelect: () => refs.actions.journalFor({ docType: "invoice", partner: row.partner, state: "unpaid", preset: "year", title: `Neplătite: ${row.name}` }) },
      { label: "Jurnalul clientului", onSelect: () => refs.actions.partnerJournal({ id: row.partner, name: row.name }) },
    ],
    empty: all.length ? "Niciun client nu se potrivește." : "Nicio factură neplătită.",
    columns: [
      { key: "name", title: "Client" },
      { key: "phone", title: "Telefon" },
      ...(data?.buckets ?? []).map((bucket, index) => ({
        key: `b${index}`, title: bucket, num: true, format: amount, total: true, value: (row) => Number(row.amounts[index]),
        tone: (row) => (index > 0 && Number(row.amounts[index]) ? "differs" : ""),
      })),
      { key: "total", title: "Total", num: true, total: true, value: (row) => Number(row.total), cell: (row) => <b>{money(row.total)}</b> },
      { key: "oldest_days", title: "Cea mai veche", num: true, format: (value) => (value ? `${value} zile` : "—") },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        <input type="search" aria-label="Caută" title="Ctrl+F" autoFocus placeholder="Caută clientul" value={text} onChange={(e) => setText(e.target.value)} />
        <button type="button" className="toggle" aria-pressed={lateOnly} onClick={() => setLateOnly(!lateOnly)}>Doar întârziate</button>
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="alert-cards">
        <div className="alert-card"><span>De încasat în total</span><strong>{money(data?.total ?? 0)} <small>lei</small></strong></div>
        <div className={`alert-card ${Number(data?.overdue) > 0 ? "dead" : ""}`}><span>Din care întârziat</span><strong>{money(data?.overdue ?? 0)} <small>lei</small></strong></div>
        <div className="alert-card"><span>Clienți cu facturi neplătite</span><strong>{all.length}</strong></div>
      </div>
      {report.view}
      <footer className="totals"><span>{report.rows.length} clienți</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}
