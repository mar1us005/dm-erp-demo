import React from "react";
import { useList } from "../../hooks/useList.js";
import { when } from "../../lib/device.js";
import { money } from "../../lib/format.js";
import { STATUS } from "./status.js";
import { shownDate as day } from "../../lib/dateText.js";


/* Fila „Istoric”: lantul documentului (din ce a fost facut si ce s-a facut din el) si cine ce a facut cu el. */
export function DocHistory({ docId, version, onOpen, rateNote = "" }) {
  const { rows: data, error } = useList(`/api/documents/${docId}/related/`, version);
  const chain = data.chain ?? [];
  const history = data.history ?? [];
  return (
    <div className="card doc-history">
      {error && <p className="error" role="alert">{error}</p>}
      {rateNote && <p className="muted">Document în valută: {rateNote}. În 1C pleacă doar suma în lei.</p>}
      <h3>Documente legate</h3>
      <table>
        <thead><tr><th>Legătura</th><th>Document</th><th>Număr</th><th>Data</th><th className="num">Total</th><th>Stare</th></tr></thead>
        <tbody>
          {chain.map((row) => (
            <tr key={row.id} onDoubleClick={() => onOpen(row.doc_type, row.id)}>
              <td>{row.relation === "source" ? "Făcut din" : "S-a făcut"}</td>
              <td><button type="button" className="link" onClick={() => onOpen(row.doc_type, row.id)}>{row.title}</button></td>
              <td>{row.number || "ciornă"}</td><td>{day(row.date)}</td><td className="num">{money(row.total)}</td><td>{STATUS[row.status] ?? row.status}</td>
            </tr>
          ))}
          {data.chain && !chain.length && <tr><td colSpan={6} className="muted">Documentul nu este legat de altele.</td></tr>}
        </tbody>
      </table>
      <h3>Istoric</h3>
      <table>
        <thead><tr><th>Când</th><th>Cine</th><th>Ce</th></tr></thead>
        <tbody>
          {history.map((row, index) => <tr key={index}><td>{when(row.time)}</td><td>{row.user || "—"}</td><td>{row.action}</td></tr>)}
          {data.history && !history.length && <tr><td colSpan={3} className="muted">Nicio schimbare încă. Aici apar salvările, înregistrarea și tipăririle documentului.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
