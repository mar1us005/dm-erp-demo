import React, { useState } from "react";
import { downloadFile, request } from "../../lib/api.js";
import { useList } from "../../hooks/useList.js";
import { usePeriod, useReport } from "../../components/Report.jsx";
import { money } from "../../lib/format.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { useRefs } from "../../state/refs.js";
import { IncomingCost } from "./IncomingCost.jsx";
import { IncomingDialog } from "./IncomingDialog.jsx";
import { handled, receiptState } from "./incomingRows.js";
import { shownDate } from "../../lib/dateText.js";

/* Facturile primite. Dublu clic pe o factura fara intrare deschide fereastra in care articolele furnizorului se
   leaga de produse si se creeaza ciorna de intrare; pe una cu intrare, deschide intrarea. */
export function Incoming() {
  const refs = useRefs();
  const { rows, error, setError, reload } = useList("/api/efactura/incoming/", refs.version);
  const status = useList("/api/efactura/status/").rows;
  const period = usePeriod("incoming", "quarter");
  const { from, to } = period;
  const [text, setText] = useState("");
  const [open, setOpen] = useRemembered("incoming", "open", false);
  const [opened, setOpened] = useState(null);
  const [cost, setCost] = useState(null);
  const [notice, setNotice] = useState("");
  const [awaiting, setAwaiting] = useState(null);
  const loadAwaiting = async () => {
    try {
      setAwaiting(await request(`/api/efactura/awaiting/?company=${refs.companies[0]?.id}&date_from=${from}&date_to=${to}`));
      setError("");
    } catch (e) {
      setError(e.message);
    }
  };
  const officialPdf = async (invoice) => {
    try {
      await downloadFile(`/api/efactura/incoming/${invoice.id}/pdf/`, `factura-${invoice.seria}-${invoice.number}.pdf`);
      setError("");
    } catch (e) {
      setError(e.message);
    }
  };
  const sync = async () => {
    try {
      const data = await request("/api/efactura/incoming/sync/", { method: "POST", body: { company: refs.companies[0]?.id, date_from: from, date_to: to } });
      setNotice(`Facturi noi: ${data.created}.`);
      setError(data.failed.length ? `Facturi necitite: ${data.failed.join("; ")}` : "");
      reload();
    } catch (e) {
      setError(e.message);
    }
  };
  const needle = text.trim().toLowerCase();
  const shown = rows.filter((row) => (!open || !handled(row)) && (!needle || `${row.seria} ${row.number} ${row.supplier_name} ${row.supplier_idno}`.toLowerCase().includes(needle)));
  const full = (row) => rows.find((item) => item.id === row.id) ?? null;
  const report = useReport({
    name: "incoming", title: "e-Factura primite", rows: shown, find: text,
    // Factura care pare de transport sau de vama se deschide direct ca cheltuiala pe intrare.
    open: (row) => (handled(row) ? refs.openDocument("receipt", handled(row)) : row.cost_hint ? setCost(full(row)) : setOpened(full(row))),
    extra: (row) => [
      ...(handled(row)
        ? [{ label: "Deschide intrarea", onSelect: () => refs.openDocument("receipt", handled(row)) }]
        : [{ label: "Leagă produsele și creează intrarea", keys: row.cost_hint ? undefined : "Enter", onSelect: () => setOpened(full(row)) }]),
      ...(row.receipt ? [] : [{
        label: row.cost_of ? "Cheltuială pe intrare: dezleagă…" : "Este cheltuială pe o intrare (transport, vamă)…",
        keys: row.cost_hint && !row.cost_of ? "Enter" : undefined, onSelect: () => setCost(full(row)),
      }]),
      { label: "PDF oficial", onSelect: () => officialPdf(row) },
    ],
    empty: rows.length ? "Nimic în acest filtru." : "Nu există facturi primite. Alege perioada și apasă „Aduce facturile”.",
    columns: [
      { key: "number", title: "Serie și număr", value: (row) => `${row.seria} ${row.number}` },
      { key: "issued_on", title: "Data", value: (row) => (row.issued_on ? shownDate(row.issued_on) : "") },
      { key: "supplier_name", title: "Furnizor" }, { key: "supplier_idno", title: "Cod fiscal" },
      { key: "total", title: "Total", num: true, total: true, value: (row) => Number(row.total) },
      { key: "products", title: "Produse", value: (row) => (handled(row) ? "" : `${row.known_lines ?? 0} din ${row.lines.length} recunoscute`) },
      { key: "supplier", title: "Furnizor în agenți", value: (row) => (row.partner ? "Da" : "Lipsește"), tone: (row) => (row.partner ? "" : "differs") },
      { key: "receipt", title: "Intrare", value: receiptState, tone: (row) => (handled(row) ? "" : "differs") },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        {period.bar}
        <button className="primary" onClick={sync}>Aduce facturile</button>
        <button onClick={loadAwaiting}>Facturi de semnat</button>
        <button type="button" className="toggle" aria-pressed={open} onClick={() => setOpen(!open)}>Doar fără intrare ({rows.filter((row) => !handled(row)).length})</button>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută număr sau furnizor" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      {status.configured === false && <p className="notice">Accesul la e-Factura nu este configurat pe server.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {awaiting && (
        <div className="card">
          <h2>Așteaptă semnătura ta în portal: {awaiting.length}</h2>
          {awaiting.length > 0 && (
            <div className="scroll">
              <table>
                <thead><tr><th>Serie și număr</th><th>Data</th><th>Furnizor</th><th>Cod fiscal</th><th className="num">Total</th></tr></thead>
                <tbody>{awaiting.map((row) => <tr key={`${row.seria}-${row.number}`}><td>{row.seria} {row.number}</td><td>{row.issued_on}</td><td>{row.supplier_name}</td><td>{row.supplier_idno}</td><td className="num">{row.total === null ? "—" : money(row.total)}</td></tr>)}</tbody>
              </table>
            </div>
          )}
        </div>
      )}
      {report.view}
      {report.menu}
      {opened && <IncomingDialog invoice={opened} onClose={() => setOpened(null)} onCost={() => { setCost(opened); setOpened(null); }} />}
      {cost && <IncomingCost invoice={cost} onClose={() => setCost(null)} onDone={reload} />}
    </section>
  );
}
