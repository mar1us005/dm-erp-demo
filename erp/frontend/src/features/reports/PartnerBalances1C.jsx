import React, { useEffect, useState } from "react";
import { useReport } from "../../components/Report.jsx";
import { request } from "../../lib/api.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";

const FILTERS = [["diff", "Cu diferență"], ["all", "Toți"]];

/* Soldul fiecărui partener: DM pe contractele de bancă față de 1C (221 − 521). Numerarul se vede separat, doar în DM. */
export function PartnerBalances1C() {
  const refs = useRefs();
  const company = refs.companies[0]?.id;
  const [data, setData] = useState(null);
  const [filter, setFilter] = useRemembered("partners-1c", "filter", "diff");
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    request(`/api/reports/partners-1c/?company=${company ?? ""}`).then(setData).catch((e) => setError(e.message));
  }, [company, refs.version]);
  const needle = text.trim().toLowerCase();
  const rows = (data?.rows ?? [])
    .filter((r) => filter === "all" || (r.difference !== null && Number(r.difference) !== 0) || r.onec === null)
    .filter((r) => !needle || `${r.name} ${r.fiscal_code} ${r.code_1c}`.toLowerCase().includes(needle));
  const differ = (data?.rows ?? []).filter((r) => r.difference !== null && Number(r.difference) !== 0).length;
  const report = useReport({
    name: "partners-1c", title: "Solduri parteneri DM ↔ 1C", rows, find: text, rowKey: (r) => r.partner, sort: "name",
    open: (r) => refs.actions.clientCard({ id: r.partner, name: r.name }),
    extra: (r) => [{ label: "Jurnalul partenerului", onSelect: () => refs.actions.partnerJournal({ id: r.partner, name: r.name }) }],
    empty: !data && !error ? "Se încarcă…" : filter === "diff" ? "Toate soldurile sunt egale cu 1C." : "Niciun partener.",
    columns: [
      { key: "name", title: "Partener" }, { key: "fiscal_code", title: "Cod fiscal" },
      { key: "code_1c", title: "Cod 1C", cell: (r) => r.code_1c || <span className="muted">nelegat</span> },
      { key: "dm_bank", title: "DM bancă", num: true, total: true, value: (r) => Number(r.dm_bank) },
      { key: "onec", title: "1C", num: true, total: true, value: (r) => (r.onec === null ? null : Number(r.onec)) },
      {
        key: "difference", title: "Diferență", num: true, total: true, value: (r) => (r.difference === null ? null : Number(r.difference)),
        tone: (r) => (Number(r.difference) ? "negative" : ""),
        cell: (r) => (r.difference === null ? "—" : Number(r.difference) ? money(r.difference) : <span className="state ok">egal</span>),
      },
      { key: "dm_cash", title: "DM numerar", num: true, value: (r) => Number(r.dm_cash), format: (value) => (value ? money(value) : "") },
    ],
  });
  return (
    <section className="content full journal" onKeyDown={report.keys}>
      <div className="tools">
        <nav className="doc-tabs journal-tabs" aria-label="Filtru">
          {FILTERS.map(([code, title]) => <button key={code} type="button" className={filter === code ? "active" : ""} onClick={() => setFilter(code)}>{title}</button>)}
        </nav>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută partener" value={text} onChange={(e) => setText(e.target.value)} />
        {data?.read_at && <span className="muted small">1C citit {new Date(data.read_at).toLocaleString("ro-MD")}</span>}
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {report.view}
      <footer className="totals"><span>{differ} parteneri cu diferență față de 1C</span><span className="muted">Pozitiv: partenerul ne datorează</span></footer>
      {report.menu}
    </section>
  );
}
