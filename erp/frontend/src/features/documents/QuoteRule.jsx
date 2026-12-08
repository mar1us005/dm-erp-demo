import React, { useEffect, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";

/* Regula dupa care oferta si contul iau pretul din piata: cati lei sub cel mai mic concurent, adaosul minim peste
   costul mediu si rotunjirea la 9. Una pentru toata firma; o schimba cine stabileste preturile. */
export function QuoteRule({ rule, onClose, onSaved }) {
  const [form, setForm] = useState(rule);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!form) request("/api/competitors/quote/?products=").then((data) => setForm(data.rule)).catch((e) => setError(e.message));
  }, [form]);
  const save = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await request("/api/competitors/quote/", { method: "PUT", body: form });
      onSaved(data.rule);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };
  const dirty = Boolean(rule && form) && JSON.stringify(rule) !== JSON.stringify(form);
  return (
    <Dialog
      title="Regula prețului din piață" subtitle="Pentru ofertă și contul de plată" onClose={onClose} dirty={dirty}
      footer={(
        <>
          <span className="spacer" />
          <button type="button" onClick={onClose}>Anulează</button>
          <button type="submit" form="quote-rule" className="primary" disabled={!form || busy}>{busy ? "Se salvează…" : "Salvează"}</button>
        </>
      )}
    >
      {error && <p className="error" role="alert">{error}</p>}
      {form && (
        <form id="quote-rule" className="form-grid" onSubmit={save}>
          <label>Lei sub cel mai mic concurent
            <input type="number" min="0" step="1" value={form.below} onChange={(e) => setForm({ ...form, below: e.target.value })} data-autofocus />
          </label>
          <label>Adaosul minim peste cost, %
            <input type="number" min="0" step="0.5" value={form.min_markup} onChange={(e) => setForm({ ...form, min_markup: e.target.value })} />
          </label>
          <label className="check"><input type="checkbox" checked={Boolean(form.nine)} onChange={(e) => setForm({ ...form, nine: e.target.checked })} />Rotunjește în sus la 9 (2.893 → 2.899)</label>
          <p className="muted">Concurenții cu marfa în stoc contează primii. Fără preț la concurenți, rândul ia prețul din fișa produsului sau din grila clientului.</p>
        </form>
      )}
    </Dialog>
  );
}
