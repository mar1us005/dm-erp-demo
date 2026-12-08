import React, { useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { confirmAction } from "../../components/Confirm.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";

/* Cele doua feluri de setari: intrarea (conturile din antetul intrarii) si vanzarea (conturile facturii). */
const KINDS = {
  purchase: {
    url: "/api/accounting-schemes/", prefix: "acc_", subtitle: "La ce conturi merge această intrare în 1C",
    fields: [["supplier", "Cont furnizor (credit)", "521.1"], ["debit", "Cont de debit", "217.1"], ["vat", "Cont TVA", "534.2"]],
  },
  sale: {
    url: "/api/sale-schemes/", prefix: "sale_", subtitle: "La ce conturi merge această factură în 1C",
    fields: [["buyer", "Cont cumpărător (debit)", "221.1"], ["revenue", "Cont de venit", "611.2"], ["vat", "Cont TVA", "534.2"], ["cost", "Cont de cost", "711.2"], ["goods", "Cont de marfă", "217.1"]],
  },
};

/**
 * Setarile contabile ale unei intrari sau ale unei facturi: la ce conturi merge documentul in 1C. Se alege o schema
 * (Marfă, Servicii…) sau se scriu conturile de mana; la intrare, pe randuri se poate pune alt cont de debit (coloana „Cont”).
 */
export function AccountingDialog({ kind = "purchase", details, setDetails, editable, showAccounts, setShowAccounts, onClose }) {
  const { url, prefix, subtitle, fields: FIELDS } = KINDS[kind];
  const list = useList(url);
  const schemes = list.rows;
  const [error, setError] = useState("");
  const [naming, setNaming] = useState(null);
  const base = schemes[0] ?? {};
  const value = (field) => details[`${prefix}${field}`] ?? "";
  const current = Object.fromEntries(FIELDS.map(([field]) => [field, value(field) || base[field] || ""]));
  const chosen = schemes.find((s) => FIELDS.every(([field]) => s[field] === current[field]));
  const pick = (name) => {
    const scheme = schemes.find((s) => s.name === name);
    if (scheme) setDetails({ [`${prefix}scheme`]: scheme.name, ...Object.fromEntries(FIELDS.map(([field]) => [`${prefix}${field}`, scheme[field]])) });
  };
  const store = async (rows) => {
    setError("");
    try {
      await request(url, { method: "PUT", body: rows });
      list.reload();
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    }
  };
  const saveAs = async (event) => {
    event.preventDefault();
    event.stopPropagation();
    const name = naming.trim();
    if (!name) return;
    const row = { name, ...current };
    if (await store([...schemes.filter((s) => s.name.toLowerCase() !== name.toLowerCase()), row])) { setDetails({ [`${prefix}scheme`]: name }); setNaming(null); }
  };
  const remove = async () => {
    if (!chosen || !(await confirmAction({ title: "Ștergi schema?", message: `Schema „${chosen.name}” dispare din listă. Documentele care au folosit-o își păstrează conturile.`, confirm: "Șterge schema", danger: true }))) return;
    await store(schemes.filter((s) => s.name !== chosen.name));
  };
  const expense = kind === "purchase" && current.debit && !current.debit.startsWith("21");
  return (
    <Dialog
      title="Setări contabile" subtitle={subtitle} onClose={onClose}
      footer={<><span className="spacer" /><button type="button" className="primary" onClick={onClose}>Gata</button></>}
    >
      {error && <p className="error" role="alert">{error}</p>}
      <div className="grid accounting">
        <label className="wide">Schemă contabilă
          <select value={chosen?.name ?? ""} onChange={(e) => pick(e.target.value)} disabled={!editable}>
            {!chosen && <option value="">Conturi scrise de mână</option>}
            {schemes.map((s) => <option key={s.name} value={s.name}>{s.name} · {FIELDS.map(([field]) => s[field]).join(" / ")}</option>)}
          </select>
        </label>
        {FIELDS.map(([field, label, example]) => (
          <label key={field}>{label}
            <input value={value(field)} placeholder={base[field] || example} maxLength={12} inputMode="decimal" onChange={(e) => setDetails({ [`${prefix}${field}`]: e.target.value, [`${prefix}scheme`]: "" })} disabled={!editable} />
          </label>
        ))}
        {kind === "purchase" && (
          <label className="check wide">
            <input type="checkbox" checked={showAccounts} onChange={(e) => setShowAccounts(e.target.checked)} />
            Arată contul pe fiecare rând, ca să pun alt cont de debit la unele produse
          </label>
        )}
        {kind === "sale" && <p className="muted wide">Costul mărfii îl calculează 1C din soldul lui (cost mediu); DM trimite doar conturile.</p>}
        {expense && (
          <p className="client-warning warn wide" role="status">
            Contul {current.debit} nu este de stocuri. În 1C un asemenea rând cere articolul de cheltuieli, pe care DM încă nu îl leagă: documentul nu pleacă singur în 1C și se introduce acolo de mână.
          </p>
        )}
        {editable && (
          <div className="wide scheme-tools">
            {naming === null
              ? <button type="button" onClick={() => setNaming(chosen?.name ?? "")}>Salvează conturile ca schemă…</button>
              : (
                <form onSubmit={saveAs} className="scheme-name">
                  <input aria-label="Numele schemei" autoFocus placeholder="Numele schemei, de exemplu Transport" value={naming} maxLength={40} onChange={(e) => setNaming(e.target.value)} />
                  <button className="primary" disabled={!naming.trim()}>Salvează</button>
                  <button type="button" onClick={() => setNaming(null)}>Renunță</button>
                </form>
              )}
            {naming === null && chosen && schemes.length > 1 && <button type="button" className="link danger-link" onClick={remove}>Șterge schema „{chosen.name}”</button>}
          </div>
        )}
      </div>
    </Dialog>
  );
}
