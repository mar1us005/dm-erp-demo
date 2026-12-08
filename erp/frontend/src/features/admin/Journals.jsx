import { DateInput } from "../../components/DateInput.jsx";
import React, { useState } from "react";
import { CheckCircle2, Download, XCircle } from "lucide-react";
import { useList } from "../../hooks/useList.js";
import { deviceName, when } from "../../lib/device.js";
import { useRefs } from "../../state/refs.js";
import { toCsvFile } from "../../lib/tableMenu.js";

const query = (values) => new URLSearchParams(Object.entries(values).filter(([, v]) => v)).toString();

function Changes({ changes }) {
  const rows = Object.entries(changes || {});
  if (!rows.length) return null;
  return (
    <ul className="diff">
      {rows.map(([field, [before, after]]) => (
        <li key={field}><b>{field}</b>: {before !== "" && <><s>{before}</s> → </>}{after}</li>
      ))}
    </ul>
  );
}

/* Un rand din jurnal ca text simplu, pentru fisierul exportat. */
export function journalLine(row, sources) {
  const changes = Object.entries(row.changes || {}).map(([field, [before, after]]) => `${field}: ${before} → ${after}`).join("; ");
  return [when(row.time), sources[row.kind] ?? row.kind, row.user, row.device || row.ip || "", row.object, [row.text, changes].filter(Boolean).join(" | ")];
}

export function journalCsv(rows, sources) {
  return toCsvFile([["Când", "Sursa", "Cine", "De unde", "Obiect", "Operațiune"], ...rows.map((row) => journalLine(row, sources))]);
}

/* Jurnalul unic: modificari, conectari, documente, inventariere, 1C si e-Factura, cu aceleasi filtre. */
export function AllJournal({ filter }) {
  const refs = useRefs();
  const [filters, setFilters] = useState({ kind: "", user: "", q: "", date_from: "", date_to: "", ...filter });
  const set = (name) => (event) => setFilters({ ...filters, [name]: event.target.value });
  const { rows: data, error } = useList(`/api/audit/journal/?${query({ ...filters, limit: 400 })}`);
  const rows = data.rows ?? [];
  const sources = Object.fromEntries((data.sources ?? []).map((source) => [source.code, source.title]));
  const save = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([journalCsv(rows, sources)], { type: "text/csv;charset=utf-8" }));
    link.download = `jurnal-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  };
  return (
    <section className="content">
      <h2>Jurnal de operațiuni</h2>
      <div className="tools">
        <select aria-label="Sursa" value={filters.kind} onChange={set("kind")}>
          <option value="">Toate sursele</option>
          {(data.sources ?? []).map((source) => <option key={source.code} value={source.code}>{source.title}</option>)}
        </select>
        <input aria-label="Utilizator" placeholder="Utilizator" value={filters.user} onChange={set("user")} />
        <input aria-label="Caută" placeholder="Denumire, cod sau text" value={filters.q} onChange={set("q")} />
        <label className="row">De la<DateInput value={filters.date_from} onChange={set("date_from")} /></label>
        <label className="row">până la<DateInput value={filters.date_to} onChange={set("date_to")} /></label>
        <button type="button" className="ghost" onClick={save} disabled={!rows.length}><Download size={14} aria-hidden="true" /> Salvează ca fișier</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="scroll fill">
        <table>
          <thead><tr><th></th><th>Când</th><th>Sursa</th><th>Cine</th><th>De unde</th><th>Obiect</th><th>Operațiune</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} onDoubleClick={row.open ? () => refs.openDocument(row.open.doc_type, row.open.doc) : undefined} title={row.open ? "Dublu clic deschide documentul" : undefined}>
                <td className="icon">{row.ok ? <CheckCircle2 size={15} color="var(--credit)" aria-label="Reușită" /> : <XCircle size={15} color="var(--debit)" aria-label="Eșuată" />}</td>
                <td>{when(row.time)}</td>
                <td>{sources[row.kind] ?? row.kind}</td>
                <td>{row.user ? <button type="button" className="link" title="Arată doar operațiunile acestui utilizator" onClick={() => setFilters({ ...filters, user: row.user })}>{row.user}</button> : "—"}</td>
                <td>{row.device || (row.user_agent ? deviceName(row.user_agent) : "")}{row.ip && <span className="muted"> {row.ip}</span>}</td>
                <td className="wrap">{row.object}</td>
                <td className="wrap">{row.text}<Changes changes={row.changes} />{row.open && <button type="button" className="link row-open" onClick={() => refs.openDocument(row.open.doc_type, row.open.doc)}>Deschide documentul</button>}</td>
              </tr>
            ))}
            {!rows.length && <tr><td colSpan="7" className="muted">Nicio operațiune pentru filtrele alese.</td></tr>}
          </tbody>
        </table>
      </div>
      {rows.length >= 400 && <p className="muted small">Sunt arătate cele mai noi 400 de rânduri. Restrânge perioada ca să vezi mai vechi.</p>}
    </section>
  );
}

export function Traffic() {
  const refs = useRefs();
  const [span, setSpan] = useState(14);
  const { rows: data, error } = useList(`/api/audit/traffic/?days=${span}`);
  const journal = (user) => refs.actions.admin("journal", { user });
  const days = data.days ?? [];
  const users = data.users ?? [];
  const highest = Math.max(1, ...days.map((d) => d.requests));
  return (
    <section className="content scrolling">
      <header className="card-head">
        <h2>Trafic, ultimele {span} zile</h2>
        <select aria-label="Perioada" value={span} onChange={(e) => setSpan(Number(e.target.value))}>
          {[7, 14, 30, 90].map((days) => <option key={days} value={days}>{days} zile</option>)}
        </select>
      </header>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="tile">
        <div className="day-bars traffic-bars" aria-hidden="true">
          {days.map((d) => (
            <div className="day-col" key={d.day}>
              <span className="day-tip"><b>{d.requests} cereri</b>{d.day.split("-").reverse().slice(0, 2).join(".")}, {d.avg_ms} ms în medie</span>
              <span className="day-bar" style={{ height: `${(d.requests / highest) * 100}%` }} />
            </div>
          ))}
        </div>
        {span <= 14 && (
          <div className="traffic-days" aria-hidden="true">
            {days.map((d) => <span key={d.day}>{d.day.split("-").reverse().slice(0, 2).join(".")}</span>)}
          </div>
        )}
        {!days.length && <p className="muted">Încă nu există trafic înregistrat.</p>}
      </div>
      <div className="scroll">
        <table>
          <thead><tr><th>Utilizator</th><th className="num">Cereri</th><th className="num">Erori de server</th><th className="num">Timp mediu</th><th></th></tr></thead>
          <tbody>
            {users.map((u) => {
              const known = u.user !== "fără cont";
              return (
                <tr key={u.user} onDoubleClick={known ? () => journal(u.user) : undefined}>
                  <td>{u.user}</td><td className="num">{u.requests}</td><td className="num">{u.errors}</td><td className="num">{u.avg_ms} ms</td>
                  <td className="num">{known && <button type="button" className="ghost" onClick={() => journal(u.user)}>Vezi în jurnal</button>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
