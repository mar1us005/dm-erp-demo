import React, { useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { useProductLists } from "./ProductFields.jsx";
import { confirmAction } from "../../components/Confirm.jsx";

const KEEP = "";

/* Aceeasi schimbare pe toate produsele alese. Se trimite doar ce ai schimbat; restul ramane cum era. */
export function BulkDialog({ ids, onClose, onDone }) {
  const lists = useProductLists();
  const [form, setForm] = useState({ warranty: KEEP, warrantyMonths: "24", serials: KEEP, vat: KEEP, minStock: KEEP, minValue: "", state: KEEP });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  const changes = {};
  if (form.warranty === "set") changes.warranty_months = Number(form.warrantyMonths) || null;
  if (form.warranty === "none") changes.warranty_months = null;
  if (form.serials) changes.tracks_serials = form.serials === "on";
  if (form.vat) changes.vat = Number(form.vat);
  if (form.minStock === "set") changes.min_stock = form.minValue;
  if (form.minStock === "none") changes.min_stock = null;
  if (form.state) changes.disabled = form.state === "inactive";
  const empty = !Object.keys(changes).length;

  const save = async (event) => {
    event.preventDefault();
    if (!(await confirmAction({
      title: `Modifici ${ids.length} produse?`, message: "Modificarea se aplică tuturor produselor alese deodată.", confirm: "Aplică",
    }))) return;
    setBusy(true);
    setError("");
    try {
      setResult(await request("/api/products/bulk/", { method: "POST", body: { ids, changes } }));
      onDone();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      title={`Modifică ${ids.length} produse`}
      subtitle="Se schimbă doar câmpurile alese; restul rămân cum sunt."
      onClose={onClose}
      dirty={!empty && !result}
      footer={result ? <button type="button" className="primary" onClick={onClose}>Închide</button> : (
        <>
          <button type="submit" form="bulk-form" className="primary" disabled={empty || busy}>{busy ? "Se salvează…" : "Aplică"}</button>
          <button type="button" onClick={onClose}>Anulează</button>
        </>
      )}
    >
      {result ? (
        <>
          <p>Am modificat {result.changed} {result.changed === 1 ? "produs" : "produse"}.</p>
          {result.skipped.length > 0 && (
            <p className="muted">
              Evidența pe serii nu s-a schimbat la {result.skipped.length} {result.skipped.length === 1 ? "produs care are" : "produse care au"} deja mișcări de stoc: {result.skipped.slice(0, 6).join(", ")}{result.skipped.length > 6 ? "…" : ""}
            </p>
          )}
        </>
      ) : (
        <form id="bulk-form" className="grid" onSubmit={save}>
          <label>Garanția
            <select value={form.warranty} onChange={set("warranty")}>
              <option value={KEEP}>Nu schimba</option><option value="set">Pune garanția</option><option value="none">Fără garanție</option>
            </select>
          </label>
          {form.warranty === "set" && <label>Luni de garanție<input type="number" min="1" value={form.warrantyMonths} onChange={set("warrantyMonths")} /></label>}
          <label>Evidența pe serii
            <select value={form.serials} onChange={set("serials")}>
              <option value={KEEP}>Nu schimba</option><option value="on">Pornită</option><option value="off">Oprită</option>
            </select>
          </label>
          <label>TVA
            <select value={form.vat} onChange={set("vat")}>
              <option value={KEEP}>Nu schimba</option>
              {lists.vatRates.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select>
          </label>
          <label>Stocul minim
            <select value={form.minStock} onChange={set("minStock")}>
              <option value={KEEP}>Nu schimba</option><option value="set">Pune stocul minim</option><option value="none">Fără stoc minim</option>
            </select>
          </label>
          {form.minStock === "set" && <label>Cantitatea minimă<input type="number" min="0" step="any" value={form.minValue} onChange={set("minValue")} required /></label>}
          <label>Starea
            <select value={form.state} onChange={set("state")}>
              <option value={KEEP}>Nu schimba</option><option value="active">Activ</option><option value="inactive">Inactiv</option>
            </select>
          </label>
        </form>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </Dialog>
  );
}
