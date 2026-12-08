import React from "react";
import { useList } from "../../hooks/useList.js";
import { when } from "../../lib/device.js";
import { money } from "../../lib/format.js";
import { groupEntries } from "./postings.js";

const qty = (value) => (value === null || value === undefined ? "" : String(Number(value)));

/* Fila „1C”: ce inregistrari asteapta DM de la 1C pentru acest document, ce a scris 1C de fapt si ce nu se potriveste. */
export function DocPostings({ docId, version }) {
  const { rows: data, error } = useList(`/api/documents/${docId}/postings/`, version);
  if (error) return <div className="card doc-history"><p className="error" role="alert">{error}</p></div>;
  if (!data.state) return <div className="card doc-history" />;
  const expected = data.expected ?? [];
  const actual = data.actual ? groupEntries(data.actual) : null;
  const problems = data.problems ?? [];
  return (
    <div className="card doc-history doc-postings">
      <p className="postings-state">
        <strong>{data.state}</strong>
        {data.code && <span> · numărul din 1C: {data.code}</span>}
        {data.document && <span className="muted"> · {data.document}</span>}
      </p>
      {data.message && <p className="client-warning warn" role="status">{data.message}</p>}
      {actual && !problems.length && <p className="client-warning ok" role="status">Înregistrările din 1C se potrivesc cu cele așteptate.</p>}
      {problems.length > 0 && (
        <div className="client-warning warn" role="alert">
          Înregistrările din 1C diferă de cele așteptate:
          <ul>{problems.map((line, index) => <li key={index}>{line}</li>)}</ul>
        </div>
      )}
      <h3>Ce așteaptă DM</h3>
      <table>
        <thead><tr><th>Debit</th><th>Credit</th><th>Ce este</th><th className="num">Cantitate</th><th className="num">Suma</th></tr></thead>
        <tbody>
          {expected.map((row) => (
            <tr key={`${row.debit}/${row.credit}`}>
              <td>{row.debit}</td><td>{row.credit}</td><td>{row.what}</td><td className="num">{qty(row.qty)}</td>
              <td className="num">{row.amount === null ? <span className="muted">o calculează 1C{row.dm_cost != null ? `; în DM ${money(row.dm_cost)}` : ""}</span> : money(row.amount)}</td>
            </tr>
          ))}
          {!expected.length && <tr><td colSpan={5} className="muted">Documentul nu face înregistrări în 1C.</td></tr>}
        </tbody>
      </table>
      <h3>Ce a scris 1C{data.checked_at ? `, citit ${when(data.checked_at)}` : ""}</h3>
      <table>
        <thead><tr><th>Debit</th><th>Credit</th><th className="num">Cantitate</th><th className="num">Suma</th></tr></thead>
        <tbody>
          {(actual ?? []).map((row) => (
            <tr key={`${row.debit}/${row.credit}`}><td>{row.debit}</td><td>{row.credit}</td><td className="num">{row.qty ? qty(row.qty) : ""}</td><td className="num">{money(row.amount)}</td></tr>
          ))}
          {!actual && <tr><td colSpan={4} className="muted">Încă necitit: înregistrările se citesc din 1C imediat după ce documentul ajunge acolo.</td></tr>}
          {actual && !actual.length && <tr><td colSpan={4} className="muted">1C nu a făcut nicio înregistrare la acest document.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
