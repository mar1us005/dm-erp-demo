import { DateInput } from "../../components/DateInput.jsx";
import React, { useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";
import { shownDate as day } from "../../lib/dateText.js";

const WORD = "RESETEAZA";
const today = () => new Date().toISOString().slice(0, 10);

/** Butonul se deschide doar cand ziua, cuvantul si parola sunt completate. */
export function canReset(form) {
  return Boolean(form.day) && form.day <= today() && form.confirm.trim().toUpperCase() === WORD && form.password.length > 0;
}

/* Resetarea: șterge tot ce s-a lucrat în DM și pornește de la soldurile din 1C la ziua aleasă. Doar administratorul. */
export function Reset() {
  const refs = useRefs();
  const info = useList("/api/system/reset/", refs.version);
  const [form, setForm] = useState(null);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const counts = info.rows?.counts;
  const set = (field) => (e) => setForm({ ...form, [field]: e.target.value });
  const run = async (event) => {
    event.preventDefault();
    setBusy(true);
    try {
      setError("");
      setResult(await request("/api/system/reset/", { method: "POST", body: form }));
      setForm(null);
      refs.bump();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card">
      <h2>Resetare</h2>
      <p className="muted">
        Șterge tot ce s-a lucrat în DM și pornește de la soldurile din 1C la ziua aleasă. Rămân produsele, partenerii, contractele,
        conturile, prețurile, regulile contabile, utilizatorii și numerotarea documentelor.
      </p>
      {counts && (
        <p>
          Acum în DM: <b>{counts.documents}</b> documente, <b>{counts.stock_moves}</b> mișcări de stoc, <b>{counts.money_moves}</b> mișcări de bani,
          {" "}<b>{counts.partner_moves}</b> decontări, <b>{counts.bank_lines}</b> rânduri de bancă.
        </p>
      )}
      {result && (
        <p className="notice" role="status">
          Resetat. DM pornește de la {day(result.day)}. Șterse: {result.deleted.documents} documente. Pregătite în ciornă: {result.openings.accounts} conturi,
          {" "}{result.openings.partners} parteneri, {result.openings.stock ? "stocul din 1C" : "fără stoc (nu există solduri citite din 1C)"}.
          Copia datelor șterse: {result.snapshot}.
        </p>
      )}
      <button type="button" className="danger" onClick={() => { setError(""); setForm({ day: "", source: "onec", confirm: "", password: "" }); }}>Resetează…</button>
      {form && (
        <Dialog
          title="Resetezi DM?" size="small" onClose={() => setForm(null)}
          footer={<>
            <button type="button" onClick={() => setForm(null)}>Renunță</button>
            <button className="danger" form="reset-form" disabled={busy || !canReset(form)}>{busy ? "Se resetează…" : "Șterge și pornește de la ziua aleasă"}</button>
          </>}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <form id="reset-form" className="grid" onSubmit={run}>
            <p className="wide">
              Se șterg <b>toate</b> documentele, stocul, banii, decontările, rezervările, rândurile de bancă și verificările cu agenții,
              inclusiv facturile deja trimise la e-Factura. Nu se poate anula din aplicație.
            </p>
            <p className="wide muted">
              Înainte de ștergere, DM salvează tot ce șterge într-un fișier lângă copiile de siguranță ({info.rows?.folder}).
              Apoi pregătește, în ciornă, soldurile din 1C: stocul, conturile bancare și datoriile partenerilor. În 1C nu se schimbă nimic.
            </p>
            <label className="wide">Ziua de la care pornește DM<DateInput data-autofocus value={form.day} max={today()} onChange={set("day")} required /></label>
            <label className="wide">Soldul conturilor bancare se ia din
              <select value={form.source} onChange={set("source")}>
                <option value="onec">1C</option><option value="bank">bancă (extrasul maib)</option>
              </select>
            </label>
            <label className="wide">Scrie {WORD} ca să confirmi<input value={form.confirm} onChange={set("confirm")} autoComplete="off" /></label>
            <label className="wide">Parola ta<input type="password" value={form.password} onChange={set("password")} autoComplete="current-password" /></label>
          </form>
        </Dialog>
      )}
    </section>
  );
}
