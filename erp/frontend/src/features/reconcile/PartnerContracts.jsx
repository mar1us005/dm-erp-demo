import { DateInput } from "../../components/DateInput.jsx";
import React, { useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { shownDate as day } from "../../lib/dateText.js";

export const CONTRACT_KINDS = [["bank", "Bancă"], ["cash", "Numerar"]];
export const CURRENCIES = [["MDL", "Lei"], ["USD", "USD"], ["EUR", "EUR"]];
export const BLANK = { kind: "bank", name: "", number: "", currency: "MDL", signed: "", ends: "", payment_days: "", is_main: false, closed: false, note: "" };

/* Campurile unui contract, aceleasi in fisa partenerului si in lista de contracte. */
export function ContractFields({ value, onChange }) {
  const set = (field) => (e) => onChange({ ...value, [field]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  return (
    <>
      <label className="wide">Denumire<input data-autofocus value={value.name} maxLength={100} onChange={set("name")} placeholder="Principal, Numerar, Garanție…" /></label>
      <label>Număr<input value={value.number} maxLength={30} onChange={set("number")} /></label>
      <label>Tip
        <select value={value.kind} onChange={set("kind")}>{CONTRACT_KINDS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
      </label>
      <label>Valuta raportului
        <select value={value.currency} onChange={set("currency")}>{CURRENCIES.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
      </label>
      <label>Plată în (zile)<input type="number" min="0" value={value.payment_days} onChange={set("payment_days")} /></label>
      <label>Semnat la<DateInput value={value.signed} onChange={set("signed")} /></label>
      <label>Valabil până la<DateInput value={value.ends} onChange={set("ends")} /></label>
      <label className="wide">Notă<input value={value.note} maxLength={250} onChange={set("note")} /></label>
      <label className="check"><input type="checkbox" checked={value.is_main} onChange={set("is_main")} />Contract principal</label>
      <label className="check"><input type="checkbox" checked={value.closed} onChange={set("closed")} />Închis</label>
      <p className="wide muted">
        {value.kind === "cash" ? "Numerar: documentele pe acest contract rămân doar în DM, nu pleacă în 1C." : "Bancă: documentele pe acest contract pleacă în 1C ca documente simple, fără contract."}
        {value.currency !== "MDL" ? ` Documentele rămân în lei; în ${value.currency} se calculează doar rapoartele.` : ""}
      </p>
    </>
  );
}

/** Contractul pregatit pentru salvare: datele goale devin nule. */
export const contractBody = (value) => ({
  ...value, signed: value.signed || null, ends: value.ends || null, payment_days: value.payment_days === "" ? null : value.payment_days,
});

/* Ce trebuie stiut despre un contract dintr-o privire: expirat, expira curand. */
export function contractWarning(contract, today = new Date()) {
  if (!contract.ends || contract.closed) return "";
  const ends = new Date(`${contract.ends}T00:00:00`);
  const days = Math.round((ends - new Date(today.toDateString())) / 86400000);
  if (days < 0) return "expirat";
  return days <= 30 ? `expiră în ${days} zile` : "";
}

/** Fila Contracte din fisa partenerului. Se salveaza pe loc, separat de restul fisei. Contractele sunt doar in DM:
    documentele pe „Bancă” pleaca in 1C simplu, cele pe „Numerar” raman in DM. Valuta e doar pentru rapoarte. */
export function PartnerContracts({ partnerId }) {
  const [version, setVersion] = useState(0);
  const contracts = useList(partnerId ? `/api/contracts/?partner=${partnerId}` : null, version).rows;
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState("");
  if (!partnerId) return <p className="wide muted">Salvează partenerul, apoi adaugi contractele.</p>;

  const save = async () => {
    try {
      setError("");
      const body = { ...contractBody(editing), partner: partnerId };
      await request(editing.id ? `/api/contracts/${editing.id}/` : "/api/contracts/", { method: editing.id ? "PATCH" : "POST", body });
      setEditing(null);
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e.message);
    }
  };
  const remove = async (contract) => {
    if (!(await confirmAction({
      title: `Ștergi contractul ${contract.name}?`, message: "Merge doar dacă nu e folosit în documente sau în verificări; altfel marchează-l ca închis.", confirm: "Șterge", danger: true,
    }))) return;
    try {
      setError("");
      await request(`/api/contracts/${contract.id}/`, { method: "DELETE" });
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e.message);
    }
  };
  const startNew = () => setEditing({ ...BLANK, is_main: !contracts.length, name: contracts.length ? "" : "Principal" });

  return (
    <div className="wide accounts-box">
      {error && <p className="error" role="alert">{error}</p>}
      <div className="accounts-list" role="listbox" aria-label="Contracte">
        {contracts.map((c) => {
          const warning = contractWarning(c);
          return (
            <div key={c.id} role="option" aria-selected={editing?.id === c.id} className={c.is_main ? "account main" : "account"} onDoubleClick={() => setEditing({ ...BLANK, ...c, payment_days: c.payment_days ?? "", signed: c.signed ?? "", ends: c.ends ?? "" })}>
              <span className="account-name">{c.name}{c.number ? ` nr. ${c.number}` : ""}</span>
              <span className="account-number">{CONTRACT_KINDS.find(([k]) => k === c.kind)?.[1]} · {c.currency}</span>
              <span className="muted">
                {c.ends ? `până la ${day(c.ends)}` : "fără termen"}{c.payment_days ? ` · plată în ${c.payment_days} zile` : ""}
              </span>
              {c.is_main && <span className="tag sync">principal</span>}
              {c.closed && <span className="tag">închis</span>}
              {warning && <span className="tag warn">{warning}</span>}
              <span className="account-actions">
                <button type="button" className="link" onClick={() => setEditing({ ...BLANK, ...c, payment_days: c.payment_days ?? "", signed: c.signed ?? "", ends: c.ends ?? "" })}>Modifică</button>
                <button type="button" className="link" onClick={() => remove(c)}>Șterge</button>
              </span>
            </div>
          );
        })}
        {!contracts.length && <p className="muted">Niciun contract. Documentele merg pe partener, în lei.</p>}
      </div>
      {editing ? (
        <div className="grid account-form" onKeyDown={(e) => { if (e.key === "Enter" && e.target.tagName === "INPUT") { e.preventDefault(); if (editing.name.trim()) save(); } }}>
          <ContractFields value={editing} onChange={setEditing} />
          <button type="button" className="primary" disabled={!editing.name.trim()} onClick={save}>{editing.id ? "Păstrează" : "Adaugă contractul"}</button>
          <button type="button" onClick={() => setEditing(null)}>Anulează</button>
        </div>
      ) : (
        <button type="button" onClick={startNew}>Adaugă contract</button>
      )}
    </div>
  );
}
