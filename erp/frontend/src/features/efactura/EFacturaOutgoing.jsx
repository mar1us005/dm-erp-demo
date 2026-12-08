import React, { useState } from "react";
import { confirmAction } from "../../components/Confirm.jsx";
import { useReport } from "../../components/Report.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { useRefs } from "../../state/refs.js";

const FILTERS = [["", "Toate"], ["error", "Cu eroare"], ["refused", "Refuzate"]];

/** Facturile unui filtru: cu eroare la trimitere sau refuzate de cumparator. */
export function outgoingFor(rows, filter) {
  if (filter === "error") return rows.filter((row) => row.state === "error");
  if (filter === "refused") return rows.filter((row) => row.refused);
  return rows;
}

/* Facturile trimise: starea lor decide ce pleaca in 1C. */
export function EFacturaOutgoing() {
  const refs = useRefs();
  const company = refs.companies[0]?.id;
  const { rows: all, error, setError, reload } = useList(`/api/efactura/outgoing/?company=${company}`, refs.version);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [filter, setFilter] = useRemembered("efactura-outgoing", "filter", "");
  const refresh = async () => {
    setBusy(true);
    try {
      setResult(await request("/api/efactura/outgoing/refresh/", { method: "POST", body: { company } }));
      setError("");
      reload();
      refs.bump();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  // Retrimiterea pleaca la SFS, deci intreaba inainte, ca din factura.
  const resend = async (row) => {
    if (!(await confirmAction({
      title: "Trimiți din nou factura la e-Factura?", confirm: "Trimite la SFS",
      message: `${row.document}: pleacă la SFS și ajunge la client. După semnare nu se mai poate modifica, doar anula prin SFS.`,
    }))) return;
    try {
      await request(`/api/documents/${row.id}/efactura-send/`, { method: "POST" });
      setError("");
    } catch (e) {
      setError(e.message);
    }
    reload();
    refs.bump();
  };
  const needle = text.trim().toLowerCase();
  const rows = outgoingFor(all, filter).filter((row) => !needle || `${row.document} ${row.partner} ${row.seria} ${row.number} ${row.message}`.toLowerCase().includes(needle));
  const report = useReport({
    name: "efactura-outgoing", title: "e-Factura trimise", rows, find: text,
    open: (row) => refs.openDocument("invoice", row.id),
    extra: (row) => (row.state === "error" ? [{ label: "Trimite din nou la SFS", onSelect: () => resend(row) }] : []),
    empty: all.length ? "Nimic în acest filtru." : "Nicio factură trimisă din aplicație.",
    columns: [
      { key: "document", title: "Document" }, { key: "date", title: "Data" }, { key: "partner", title: "Client" },
      { key: "total", title: "Total", num: true, total: true, value: (row) => Number(row.total) },
      { key: "efactura", title: "e-Factura", value: (row) => `${row.seria} ${row.number}`.trim() },
      { key: "label", title: "Stare", tone: (row) => (row.state === "error" || row.refused ? "negative" : "") },
      { key: "message", title: "Mesaj" },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        <button className="primary" disabled={busy} onClick={refresh}>{busy ? "Se actualizează…" : "Actualizează stările"}</button>
        <div className="toggles" role="group" aria-label="Filtru">
          {FILTERS.map(([code, title]) => <button key={code} type="button" className="toggle" aria-pressed={filter === code} onClick={() => setFilter(code)}>{title} ({outgoingFor(all, code).length})</button>)}
        </div>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută document, client sau număr" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {result && <p className="notice" role="status">Verificate: {result.checked}. Schimbate: {result.changed}. Acceptate la SFS: {result.accepted}. Refuzate la SFS: {result.rejected.length}.</p>}
      {result?.skipped.length > 0 && <p className="error" role="alert">SFS nu a răspuns pentru: {result.skipped.join(", ")}.</p>}
      {report.view}
      <footer className="totals"><span>{report.rows.length} facturi</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}
