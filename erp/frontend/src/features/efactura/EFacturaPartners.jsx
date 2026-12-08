import React, { useState } from "react";
import { useReport } from "../../components/Report.jsx";
import { request } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";

// Ultima verificare ramane cat e deschisa aplicatia: inchiderea ferestrei nu o pierde.
let kept = null;

/* Partenerii comparati cu registrul SFS. Denumirea din aplicatie nu se schimba. */
export function EFacturaPartners() {
  const refs = useRefs();
  const [result, setResultState] = useState(kept);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const setResult = (value) => { kept = value; setResultState(value); };
  const check = (fill, partner) => async () => {
    setBusy(true);
    try {
      const data = await request("/api/efactura/partners/check/", { method: "POST", body: { fill, ...(partner ? { partner } : {}) } });
      // Verificarea unui singur partener inlocuieste doar randul lui.
      setResult(partner && result ? { ...result, rows: [...result.rows.filter((row) => row.id !== partner), ...data.rows], errors: data.errors } : data);
      setError("");
      if (fill) refs.bump();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  const needle = text.trim().toLowerCase();
  const rows = (result?.rows ?? []).filter((row) => !needle || `${row.name} ${row.fiscal_code} ${row.sfs_name} ${row.problem}`.toLowerCase().includes(needle));
  const report = useReport({
    name: "efactura-partners", title: "Parteneri la SFS", rows, find: text, sort: "name",
    open: (row) => refs.actions.clientCard({ id: row.id, name: row.name }),
    extra: (row) => [
      { label: "Verifică din nou doar acest partener", onSelect: check(false, row.id) },
      { label: "Completează-i adresa și codul TVA lipsă", disabled: row.problem !== "Are date de completat", onSelect: check(true, row.id) },
    ],
    empty: result ? "Niciun partener cu observații." : "Apasă „Verifică partenerii”. Verificarea doar citește datele.",
    columns: [
      { key: "name", title: "Partener" }, { key: "fiscal_code", title: "Cod fiscal" },
      { key: "sfs_name", title: "Denumire la SFS" }, { key: "problem", title: "Observație" },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        <button className="primary" disabled={busy} onClick={check(false)}>{busy ? "Se verifică…" : "Verifică partenerii"}</button>
        <button disabled={busy || !result} onClick={check(true)}>Completează adresa și codul TVA lipsă</button>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută partener sau observație" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {result?.errors.map((message) => <p key={message} className="error" role="alert">{message}</p>)}
      {result?.checked !== undefined && <p className="notice" role="status">Verificați: {result.checked}. Fără observații: {result.ok}. Completați acum: {result.filled}.</p>}
      {report.view}
      <footer className="totals"><span>{report.rows.length} parteneri cu observații</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}
