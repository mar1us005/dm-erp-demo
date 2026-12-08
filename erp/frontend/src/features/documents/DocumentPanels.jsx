import React from "react";
import { money } from "../../lib/format.js";
import { ASK } from "./documentModel.js";

/* Plata facturii pe loc, din unul sau mai multe conturi: suma fiecarui cont, apoi „Confirmă plata”. */
export function PayingCard({ total, paying, accounts, onPart, onConfirm, onCancel }) {
  return (
    <div className="card pay" role="group" aria-label="Plata facturii">
      <strong>Total de plată {money(total)}</strong>
      {paying.map((part, i) => (
        <div key={i} className="pay-row">
          <select aria-label={`Cont ${i + 1}`} value={part.account} onChange={(e) => onPart(i, { account: e.target.value })}>
            <option value="">Alege contul</option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
          <input aria-label={`Sumă ${i + 1}`} type="number" step="0.01" min="0" value={part.amount} onChange={(e) => onPart(i, { amount: e.target.value })} />
        </div>
      ))}
      <div className="actions-row">
        <button className="primary" onClick={onConfirm}>Confirmă plata</button>
        <button onClick={onCancel}>Renunță</button>
      </div>
    </div>
  );
}

/* Intrebarea din bara documentului: un procent sau o suma (pret dupa cost, reducere), randuri lipite din Excel
   sau numele sablonului. */
export function AskCard({ ask, onChange, onSubmit }) {
  const edit = (e) => onChange({ ...ask, value: e.target.value });
  return (
    <form className="card pay" aria-label={ASK[ask.kind]} onSubmit={onSubmit}>
      <strong>{ASK[ask.kind]}</strong>
      {ask.kind === "paste" && (
        <textarea aria-label="Rânduri copiate din Excel" rows="6" autoFocus placeholder={"cod	cantitate	preț — câte un produs pe rând"} value={ask.value} onChange={edit} />
      )}
      {ask.kind === "template" && <input aria-label="Numele șablonului" maxLength={60} autoFocus placeholder="Abonament lunar" value={ask.value} onChange={edit} />}
      {ask.kind !== "paste" && ask.kind !== "template" && (
        <input aria-label={ASK[ask.kind]} type="number" step="0.01" min="0" max={ask.kind.startsWith("discount") ? "100" : undefined} autoFocus value={ask.value} onChange={edit} />
      )}
      <div className="actions-row">
        <button className="primary" disabled={ask.value.trim() === ""}>{ask.kind === "paste" ? "Adaugă rândurile" : ask.kind === "template" ? "Salvează șablonul" : "Aplică"}</button>
        <button type="button" onClick={() => onChange(null)}>Renunță</button>
      </div>
    </form>
  );
}
