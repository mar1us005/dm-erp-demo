import React, { useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";

const LANGUAGES = [["ro", "Română"], ["ru", "Rusă"], ["en", "Engleză"]];

/* Numerotarea documentelor si limba propusa la tiparire. Numarul urmator nu poate repeta unul deja dat. */
export function DocSettings() {
  const refs = useRefs();
  const company = refs.companies[0]?.id;
  const url = company ? `/api/system/documents/?company=${company}` : "";
  const { rows: loaded, error, setError } = useList(url);
  const [saved, setSaved] = useState(null);
  const [editing, setEditing] = useState(null);
  const [notice, setNotice] = useState("");
  const data = saved ?? loaded;
  const send = async (body, done) => {
    setNotice("");
    try {
      setSaved(await request(url, { method: "PATCH", body }));
      setError("");
      setNotice(done);
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    }
  };
  const save = async (event) => {
    event.preventDefault();
    const { row, prefix, next } = editing;
    if (await send({ doc_type: row.doc_type, prefix, next }, `Numerotarea pentru „${row.title}” a fost schimbată.`)) setEditing(null);
  };
  const rows = data.numbering ?? [];
  return (
    <section className="content">
      <h2>Numerotarea documentelor</h2>
      {error && !editing && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      <div className="scroll fill">
        <table>
          <thead><tr><th>Document</th><th>Prefix</th><th className="num">Ultimul număr dat</th><th>Următorul va fi</th><th></th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.doc_type} onDoubleClick={() => { setError(""); setEditing({ row, prefix: row.prefix, next: String(row.next) }); }}>
                <td>{row.title}</td>
                <td>{row.prefix}{row.prefix !== row.default_prefix && <span className="muted"> (implicit {row.default_prefix})</span>}</td>
                <td className="num">{row.last || "—"}</td>
                <td>{row.example}</td>
                <td className="num"><button type="button" className="ghost" onClick={() => { setError(""); setEditing({ row, prefix: row.prefix, next: String(row.next) }); }}>Modifică</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.print_lang && (
        <form className="row-form print-lang" onSubmit={(event) => event.preventDefault()}>
          <label>Limba propusă la tipărirea documentelor
            <select value={data.print_lang} onChange={(e) => send({ print_lang: e.target.value }, "Limba de tipărire a fost schimbată.")}>
              {LANGUAGES.map(([code, title]) => <option key={code} value={code}>{title}</option>)}
            </select>
          </label>
        </form>
      )}
      {editing && (
        <Dialog
          title={`Numerotare: ${editing.row.title}`}
          subtitle="Schimbarea se notează în jurnal și se aplică de la următorul document înregistrat."
          size="small"
          dirty={editing.prefix !== editing.row.prefix || editing.next !== String(editing.row.next)}
          onClose={() => setEditing(null)}
          footer={<><button type="button" onClick={() => setEditing(null)}>Anulează</button><button className="primary" form="numbering-form">Salvează</button></>}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <form id="numbering-form" className="stack" onSubmit={save}>
            <label>Prefix, 1–6 litere sau cifre
              <input data-autofocus maxLength={6} required value={editing.prefix} onChange={(e) => setEditing({ ...editing, prefix: e.target.value.toUpperCase() })} />
            </label>
            <label>Următorul număr
              <input type="number" min="1" required value={editing.next} onChange={(e) => setEditing({ ...editing, next: e.target.value })} />
            </label>
            <p className="muted small">Următorul document va fi {editing.prefix || "?"}-{String(editing.next || 0).padStart(6, "0")}.</p>
          </form>
        </Dialog>
      )}
    </section>
  );
}
