import React, { useCallback, useState } from "react";
import { ContextMenu } from "../../components/ContextMenu.jsx";
import { Dialog } from "../../components/Dialog.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { useRefs } from "../../state/refs.js";

const TONES = { "În stoc": "ok", Rezervat: "info", "În garanție (RMA)": "warn", Vândut: "muted", Casat: "muted" };
const date = (value) => (value ? new Date(value).toLocaleDateString("ro-MD") : "—");

/** Zilele in depozit, colorate dupa pragurile din cerinte: 30 de zile, un an, doi ani. */
export function ageTone(days, sold) {
  if (sold) return "";
  if (days > 730) return "age dead";
  if (days > 365) return "age slow";
  if (days > 30) return "age old";
  return "age fresh";
}

/* Registrul seriilor: fiecare bucata, starea ei, costul in lei si dolari, zilele in depozit si marja. */
export function Serials() {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [version, setVersion] = useState(0);
  const [menu, setMenu] = useState(null);
  const [rma, setRma] = useState(null);
  const [error, setError] = useState("");
  const [history, setHistory] = useState(null);
  const refs = useRefs();
  const url = `/api/serials/register/?q=${encodeURIComponent(query)}&status=${encodeURIComponent(status)}`;
  const { rows: data, error: loadError } = useList(url, version);
  const rows = data.rows ?? [];
  const counts = data.counts ?? {};
  const withCost = Boolean(data.with_cost);
  const closeMenu = useCallback(() => setMenu(null), []);

  const act = async (row, action, note = "") => {
    if (action === "back" && !(await confirmAction({
      title: `Seria ${row.number} a revenit din garanție?`, message: "Seria trece înapoi în stoc și poate fi vândută.", confirm: "A revenit",
    }))) return;
    try {
      setError("");
      await request(`/api/serials/${row.id}/rma/`, { method: "POST", body: { action, note } });
      setRma(null);
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e.message);
    }
  };
  // Cum s-a format costul seriei: intrarea si fiecare reevaluare.
  const showHistory = async (row) => {
    try {
      setError("");
      setHistory({ row, steps: await request(`/api/serials/${row.id}/cost-history/`) });
    } catch (e) {
      setError(e.message);
    }
  };
  const rowMenu = (event, row) => {
    event.preventDefault();
    const items = [{ label: "Copiază seria", onSelect: () => navigator.clipboard?.writeText(row.number) }];
    if (withCost) items.push({ label: "Istoricul costului", onSelect: () => showHistory(row) });
    if (row.status === "În stoc" || row.status === "Rezervat") items.push({ label: "Trimite în garanție (RMA)…", onSelect: () => setRma({ row, note: "" }) });
    if (row.status === "În garanție (RMA)") items.push({ label: "A revenit din garanție", onSelect: () => act(row, "back") });
    setMenu({ x: event.clientX, y: event.clientY, items });
  };

  return (
    <section className="content full">
      <div className="tools">
        <input type="search" aria-label="Caută serie" placeholder="Caută serie sau produs" value={query} onChange={(e) => setQuery(e.target.value)} autoFocus />
        <div className="toggles" role="group" aria-label="Stare">
          <button type="button" className="toggle" aria-pressed={!status} onClick={() => setStatus("")}>Toate</button>
          {(data.statuses ?? []).map((name) => (
            <button key={name} type="button" className="toggle" aria-pressed={status === name} onClick={() => setStatus(status === name ? "" : name)}>
              {name} <span className="count">{counts[name] ?? 0}</span>
            </button>
          ))}
        </div>
      </div>
      {(error || loadError) && <p className="error" role="alert">{error || loadError}</p>}
      <div className="scroll fill">
        <table>
          <thead>
            <tr>
              <th>Serie</th><th>Produs</th><th>Stare</th><th>Depozit</th><th>Intrare</th><th className="num">Zile</th>
              {withCost && <><th className="num">Cost, lei</th><th className="num">Cost, USD</th></>}
              <th>Vânzare</th><th>Client</th>
              {withCost && <><th className="num">Preț</th><th className="num">Marjă</th></>}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} onContextMenu={(e) => rowMenu(e, row)} title={row.rma_note || undefined}>
                <td>{row.number}</td>
                <td>{row.product_name}</td>
                <td><span className={`state ${TONES[row.status] ?? ""}`}>{row.status}</span></td>
                <td>{row.warehouse_name}</td>
                <td>{date(row.received)} · {row.receipt}</td>
                <td className="num"><span className={ageTone(row.days, Boolean(row.sale))}>{row.days}</span></td>
                {withCost && <><td className="num">{row.cost == null ? "—" : money(row.cost)}</td><td className="num">{row.cost_usd == null ? "—" : money(row.cost_usd)}</td></>}
                <td>{row.sale ? `${row.sale} · ${date(row.sale_date)}` : "—"}</td>
                <td>{row.client || "—"}</td>
                {withCost && <><td className="num">{row.sale_price == null ? "—" : money(row.sale_price)}</td><td className={`num ${Number(row.margin) < 0 ? "negative" : ""}`}>{row.margin == null ? "—" : money(row.margin)}</td></>}
              </tr>
            ))}
            {!rows.length && <tr><td colSpan="12" className="muted">Nu există serii.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="muted list-foot">{rows.length} serii · clic dreapta pe o serie pentru garanție (RMA) și istoricul costului. Costul în USD folosește cursul maib (vinde), iar unde lipsește, cursul BNM din ziua intrării.</p>
      {menu && <ContextMenu {...menu} onClose={closeMenu} />}
      {history && (
        <Dialog title="Istoricul costului" subtitle={`${history.row.number} · ${history.row.product_name}`} size="small" onClose={() => setHistory(null)}>
          <table>
            <thead><tr><th>Data</th><th>Document</th><th className="num">Cost, lei</th></tr></thead>
            <tbody>
              {history.steps.map((step) => (
                <tr key={`${step.document}-${step.date}`}>
                  <td>{date(step.date)}</td>
                  <td>
                    <button type="button" className="link" onClick={() => refs.openDocument?.(step.doc_type, step.document)}>
                      {step.doc_type === "revaluation" ? "Reevaluare" : step.doc_type === "receipt" ? "Intrare" : "Document"} {step.number}
                    </button>
                  </td>
                  <td className="num">{money(step.cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted">Costul se schimbă la intrare și la reevaluare; transferul și returul îl păstrează.</p>
        </Dialog>
      )}
      {rma && (
        <Dialog
          title="Trimite în garanție (RMA)"
          subtitle={`${rma.row.number} · ${rma.row.product_name}`}
          size="small"
          onClose={() => setRma(null)}
          footer={<><button type="button" onClick={() => setRma(null)}>Anulează</button><button type="button" className="primary" onClick={() => act(rma.row, "send", rma.note)}>Trimite</button></>}
        >
          <label>Motivul<input data-autofocus value={rma.note} onChange={(e) => setRma({ ...rma, note: e.target.value })} placeholder="de exemplu: nu pornește" /></label>
          <p className="muted">Seria rămâne în evidență, dar nu se poate vinde până revine.</p>
        </Dialog>
      )}
    </section>
  );
}
