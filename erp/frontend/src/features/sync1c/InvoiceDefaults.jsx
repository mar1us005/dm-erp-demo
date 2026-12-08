import React, { useEffect, useState } from "react";
import { request } from "../../lib/api.js";

const FIELDS = [
  ["description", "Descriere livrare", "Marfa", 60],
  ["loading", "Adresa de încărcare", "mun. Chișinău, str. …", 200],
  ["carrier_code", "Transportator: codul din 1C", "codul din „Контрагенты”", 20],
  ["carrier_name", "Transportator: numele", "cum apare în 1C", 120],
  ["handed_by_code", "A predat marfa: codul din 1C", "codul din „Сотрудники”", 20],
  ["handed_by_name", "A predat marfa: numele", "cum apare în 1C", 120],
];

/* Ce se pune pe fiecare factura trimisa in 1C. Se completeaza o data; descarcarea este mereu adresa clientului. */
export function InvoiceDefaults({ canEdit }) {
  const [saved, setSaved] = useState(null);
  const [form, setForm] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    request("/api/sync1c/invoice-defaults/").then((data) => { setSaved(data); setForm(data); }).catch((e) => setError(e.message));
  }, []);
  if (!form) return error ? <div className="card"><p className="error" role="alert">{error}</p></div> : null;
  const changed = FIELDS.some(([key]) => (form[key] ?? "") !== (saved[key] ?? ""));
  const save = async (event) => {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      const data = await request("/api/sync1c/invoice-defaults/", { method: "PUT", body: form });
      setSaved(data);
      setForm(data);
      setNotice("Salvat. Se aplică de la următoarea factură trimisă în 1C.");
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <form className="card invoice-defaults" onSubmit={save}>
      <h2>Factura în 1C</h2>
      <p className="muted">Aceleași la fiecare factură. Seria, numărul și data vin din e-Factura; descărcarea este adresa clientului.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      <div className="grid">
        {FIELDS.map(([key, label, example, size]) => (
          <label key={key}>{label}
            <input value={form[key] ?? ""} placeholder={example} maxLength={size} onChange={(e) => setForm({ ...form, [key]: e.target.value })} disabled={!canEdit} />
          </label>
        ))}
      </div>
      {canEdit
        ? <div className="tools"><button className="primary" disabled={!changed}>Salvează</button>{changed && <button type="button" onClick={() => setForm(saved)}>Renunță</button>}</div>
        : <p className="muted">Le schimbă administratorul.</p>}
    </form>
  );
}
