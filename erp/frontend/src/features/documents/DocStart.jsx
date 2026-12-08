import React, { useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { useRowList, useUndo } from "../../components/RowList.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { shownDate as day } from "../../lib/dateText.js";


/* Din ce document se face returul: facturile sau intrarile inregistrate, cu cautare dupa numar sau partener. */
export function SourceDialog({ docType, title, onClose }) {
  const refs = useRefs();
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const { rows, error: failed } = useList(`/api/document-sources/?doc_type=${docType}&q=${encodeURIComponent(text.trim())}`);
  const start = async (source) => {
    try {
      const created = await request(`/api/documents/${source.id}/derive/`, { method: "POST", body: { doc_type: docType } });
      refs.bump();
      onClose();
      refs.openDocument(docType, created.id);
    } catch (e) {
      setError(e.message);
    }
  };
  const list = useRowList({ rows, open: start });
  return (
    <Dialog title={title} subtitle="Alege documentul din care se face" onClose={onClose} footer={<button type="button" onClick={onClose}>Renunță</button>}>
      <div onKeyDown={list.keys}>
        <input type="search" data-autofocus aria-label="Caută" placeholder="Caută după număr sau partener" value={text} onChange={(e) => setText(e.target.value)} />
        {(error || failed) && <p className="error" role="alert">{error || failed}</p>}
        <div className="scroll row-list source-list" {...list.area}>
          <table>
            <thead><tr><th>Document</th><th>Număr</th><th>Data</th><th>Partener</th><th className="num">Total</th></tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} {...list.row(row)}>
                  <td>{row.title}</td><td>{row.number}</td><td>{day(row.date)}</td><td>{row.partner_name || "—"}</td><td className="num">{money(row.total)}</td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={5} className="muted">Niciun document înregistrat din care să se poată face.</td></tr>}
            </tbody>
          </table>
        </div>
        <p className="muted">Enter sau dublu clic alege documentul.</p>
      </div>
      {list.menu}
    </Dialog>
  );
}

/* Sabloanele de documente: se deschid, se sterg. Se fac din document, cu „Salvează ca șablon”. */
export function TemplatesDialog({ templates, onOpen, onClose }) {
  const refs = useRefs();
  const [error, setError] = useState("");
  const undo = useUndo();
  const rows = templates.filter((row) => !undo.hidden.has(row.id)).map((row) => ({
    ...row, type_title: refs.types.find((type) => type.code === row.doc_type)?.title ?? row.doc_type,
    partner_name: refs.partners.find((p) => p.id === row.partner)?.name ?? "—",
  }));
  const remove = (group) => undo.later(group, async () => {
    try {
      for (const row of group) await request(`/api/document-templates/${row.id}/`, { method: "DELETE" });
    } catch (e) {
      setError(e.message);
    }
    refs.bump();
  }, group.length === 1 ? `Șablonul „${group[0].name}” a fost șters.` : `${group.length} șabloane au fost șterse.`);
  const list = useRowList({ rows, open: (row) => { onClose(); onOpen(row); }, remove });
  return (
    <Dialog title="Șabloane de documente" onClose={onClose} footer={<button type="button" className="primary" onClick={onClose}>Gata</button>}>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="scroll row-list source-list" onKeyDown={list.keys} {...list.area}>
        <table>
          <thead><tr><th>Șablon</th><th>Document</th><th>Partener</th><th className="num">Rânduri</th><th className="more-cell" /></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} {...list.row(row)}>
                <td>{row.name}</td><td>{row.type_title}</td><td>{row.partner_name}</td><td className="num">{row.lines.length}</td>
                {list.more(row, row.name)}
              </tr>
            ))}
            {!rows.length && <tr><td colSpan={5} className="muted">Niciun șablon. Se face din document: „Mai multe”, apoi „Salvează ca șablon”.</td></tr>}
          </tbody>
        </table>
      </div>
      {undo.toast}
      {list.menu}
    </Dialog>
  );
}
