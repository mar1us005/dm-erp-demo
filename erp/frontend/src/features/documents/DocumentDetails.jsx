import { DateInput } from "../../components/DateInput.jsx";
import React from "react";
import { useList } from "../../hooks/useList.js";
import { money } from "../../lib/format.js";
import { RatePicker } from "../rates/RatePicker.jsx";
import { MANUAL, defaultRateType, rateOf } from "../rates/rateTypes.js";
import { COST_KINDS, costRows, costsTotal } from "./receiptCosts.js";
import { dayOrDash as day } from "../../lib/dateText.js";


/* Filele „Date suplimentare” si „Document”, cu datele din TN: factura furnizorului, transport, delegatie, livrare. */

const KINDS = [["invoice", "Factură fiscală"], ["purchase_book", "Înregistrare în registrul de cumpărări"], ["waybill", "Aviz de însoțire (TTN)"], ["purchase_act", "Act de achiziție"]];

/* Suma scrisa de pe factura furnizorului se compara cu documentul: o diferenta arata un rand lipsa sau un pret gresit.
   Intoarce propozitia de aratat sau un text gol. */
export function originalGap(details, total, vat) {
  const gap = (written, ours) => (written === undefined || written === "" || Math.abs(Number(written) - ours) < 0.005 ? null : Number(written) - ours);
  const [totalGap, vatGap] = [gap(details?.original_total, total), gap(details?.original_vat, vat)];
  if (totalGap === null && vatGap === null) return "";
  const parts = [totalGap !== null && `totalul diferă cu ${money(totalGap)} lei`, vatGap !== null && `TVA diferă cu ${money(vatGap)} lei`].filter(Boolean);
  return `Factura furnizorului nu se potrivește cu documentul: ${parts.join(", ")}.`;
}

/* Seria, numarul si data facturii furnizorului stau in antetul intrarii; aici raman felul documentului si sumele. */
export function OriginalDocument({ details, set, editable, incoming = null, onOpenIncoming }) {
  return (
    <>
    {incoming && (
      <fieldset className="detail-group">
        <legend>e-Factura primită</legend>
        <dl className="facts wide">
          <dt>Seria și numărul</dt><dd>{incoming.seria} {incoming.number}</dd>
          <dt>Data emiterii</dt><dd>{day(incoming.issued_on)}</dd>
          <dt>Furnizor</dt><dd>{incoming.supplier_name || "—"}</dd>
          <dt>Cod fiscal</dt><dd>{incoming.supplier_idno}</dd>
          <dt>Total cu TVA</dt><dd>{money(incoming.total)}</dd>
          <dt>din care TVA</dt><dd>{money(incoming.vat_total)}</dd>
          <dt>Rânduri</dt><dd>{incoming.lines}</dd>
        </dl>
        {onOpenIncoming && <button type="button" className="link" onClick={() => onOpenIncoming()}>Deschide e-Factura primite</button>}
      </fieldset>
    )}
    <fieldset className="detail-group">
      <legend>Factura furnizorului</legend>
      <div className="kinds wide" role="radiogroup" aria-label="Felul documentului">
        {KINDS.map(([code, label]) => (
          <label key={code} className="check">
            <input type="radio" name="original-kind" checked={(details.original_kind ?? "") === code} onChange={() => set("original_kind", code)} disabled={!editable} />{label}
          </label>
        ))}
      </div>
      <label>Total pe factură, cu TVA<input type="number" step="0.01" min="0" value={details.original_total ?? ""} onChange={(e) => set("original_total", e.target.value)} disabled={!editable} /></label>
      <label>din care TVA<input type="number" step="0.01" min="0" value={details.original_vat ?? ""} onChange={(e) => set("original_vat", e.target.value)} disabled={!editable} /></label>
      <label className="check"><input type="checkbox" checked={Boolean(details.in_hand)} onChange={(e) => set("in_hand", e.target.checked)} disabled={!editable} />Documentul original este în mână</label>
    </fieldset>
    </>
  );
}

const RARE = ["vehicle", "proxy_number", "proxy_date", "proxy_person", "attached_docs"];

/* Campurile rare ale facturii, cele care ajung in antetul din 1C. Stau stranse pana cand e ceva de scris in ele. */
export function Transport({ details, set, editable }) {
  // Lungimile sunt cele pe care le pastreaza 1C in antetul facturii.
  const text = (key, label, size, extra = {}) => (
    <label {...extra}>{label}<input value={details[key] ?? ""} maxLength={size} onChange={(e) => set(key, e.target.value)} disabled={!editable} /></label>
  );
  const filled = RARE.some((key) => details[key]);
  return (
    <details className="detail-fold" open={filled || undefined}>
      <summary>Transport și delegație, doar la nevoie{filled ? "" : " · necompletate"}</summary>
      <fieldset className="detail-group">
        <legend>Pleacă în 1C pe factură</legend>
        {text("vehicle", "Mașina", 60)}
        {text("proxy_number", "Delegația nr.", 10)}
        <label>Delegația din<DateInput value={details.proxy_date ?? ""} onChange={(e) => set("proxy_date", e.target.value)} disabled={!editable} /></label>
        {text("proxy_person", "Eliberată pentru", 50)}
        {text("attached_docs", "Documente anexate", 200, { className: "wide" })}
      </fieldset>
    </details>
  );
}

/**
 * Banii facturii din fila „Document”: cheltuiala aditionala (cui, pe ce contract, in ce
 * valuta si la ce curs; la inregistrare devine datorie catre acel agent) si venitul brut al facturii.
 */
export function InvoiceMoney({ details, setDetails, editable, doc, margins, partners, rateTable, onPickPartner, onOpenDocument }) {
  const agent = partners.find((p) => String(p.id) === String(details.exp_partner));
  const contracts = useList(details.exp_partner ? `/api/contracts/?partner=${details.exp_partner}` : null).rows.filter((c) => !c.closed);
  const currency = details.exp_currency || "MDL";
  // Tipul de curs al cheltuielii: cel ales, altfel cel implicit pentru cheltuieli („exp_rate_manual” e bifa veche).
  const rateType = details.exp_rate_type || (details.exp_rate_manual ? MANUAL : defaultRateType(rateTable, "sale_expense", details.exp_partner));
  const rate = currency === "MDL" ? 1 : rateType === MANUAL ? Number(details.exp_rate) || 0 : rateOf(rateTable, rateType, currency) || 0;
  const expense = doc?.expense ? Number(doc.expense.total) : Math.round((Number(details.exp_amount) || 0) * rate * 100) / 100;
  const cost = margins ? Object.values(margins).reduce((sum, m) => sum + Number(m.cost), 0) : null;
  const profit = margins ? Object.values(margins).reduce((sum, m) => sum + Number(m.margin), 0) : null;
  return (
    <>
      <fieldset className="detail-group">
        <legend>Cheltuieli adiționale</legend>
        <label>Cui
          <button type="button" className="bank-field" onClick={onPickPartner} disabled={!editable} title="Agentul căruia îi datorăm cheltuiala">
            <span>{agent?.name ?? "Alege agentul"}</span><span aria-hidden="true">…</span>
          </button>
        </label>
        <label>Contract
          <select value={details.exp_contract ?? ""} onChange={(e) => setDetails({ exp_contract: e.target.value })} disabled={!editable || !details.exp_partner}>
            <option value="">Cel implicit</option>
            {contracts.map((c) => <option key={c.id} value={c.id}>{c.name}{c.currency !== "MDL" ? ` · ${c.currency}` : ""}</option>)}
          </select>
        </label>
        <label>Sumă<input type="number" min="0" step="0.01" value={details.exp_amount ?? ""} onChange={(e) => setDetails({ exp_amount: e.target.value })} disabled={!editable} /></label>
        <label>Valută
          <select value={currency} onChange={(e) => setDetails({ exp_currency: e.target.value, exp_rate_manual: false, exp_rate_type: "", exp_rate: "" })} disabled={!editable}>
            <option value="MDL">Lei</option><option value="USD">USD</option><option value="EUR">EUR</option>
          </select>
        </label>
        {currency !== "MDL" && (
          <RatePicker
            table={rateTable} currency={currency} type={rateType} rate={details.exp_rate} disabled={!editable} compact
            onChange={(next) => setDetails({ exp_rate_type: next.rate_type, exp_rate: next.rate, exp_rate_manual: false })}
          />
        )}
        <label className="wide">Pentru ce<input value={details.exp_note ?? ""} maxLength={200} onChange={(e) => setDetails({ exp_note: e.target.value })} disabled={!editable} /></label>
        {doc?.expense?.document && <button type="button" className="link" onClick={() => onOpenDocument("sale_expense", doc.expense.document)}>Deschide datoria {doc.expense.number}</button>}
      </fieldset>
      <fieldset className="detail-group">
        <legend>Venit brut</legend>
        <dl className="facts wide">
          <dt>Costul mărfii, cu TVA</dt><dd>{cost === null ? "se știe după înregistrare" : money(cost)}</dd>
          <dt>Cheltuieli adiționale, lei</dt><dd>{money(expense)}</dd>
          <dt>Venit brut pe factură</dt><dd><strong>{profit === null ? "—" : money(profit - expense)}</strong></dd>
        </dl>
      </fieldset>
    </>
  );
}

/**
 * Cheltuielile pe intrare (transport, vama), ca „Дополнительные расходы” din 1C: cui datoram si cat, in lei, fara TVA.
 * La inregistrare fiecare devine datorie catre agentul ei, iar suma se imparte pe randuri dupa valoare si intra in cost.
 */
export function ReceiptCosts({ details, setDetails, editable, partners, goods, onPickPartner }) {
  const rows = costRows(details);
  const total = costsTotal(details);
  const put = (index, patch) => setDetails({ costs: rows.map((row, at) => (at === index ? { ...row, ...patch } : row)) });
  const add = () => setDetails({ costs: [...rows, { kind: rows.some((row) => row.kind === "transport") ? "customs" : "transport", partner: "", amount: "", note: "" }] });
  const drop = (index) => setDetails({ costs: rows.filter((_, at) => at !== index) });
  const nameOf = (id) => partners.find((p) => String(p.id) === String(id))?.name;
  return (
    <fieldset className="detail-group receipt-costs">
      <legend>Cheltuieli pe intrare</legend>
      {rows.length > 0 && (
        <table className="wide">
          <thead><tr><th>Fel</th><th>Cui datorăm</th><th className="num">Sumă, lei</th><th>Pentru ce</th>{editable && <th aria-label="Șterge" />}</tr></thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td>
                  <select aria-label="Felul cheltuielii" value={row.kind} onChange={(e) => put(index, { kind: e.target.value })} disabled={!editable}>
                    {COST_KINDS.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
                  </select>
                </td>
                <td>
                  <button type="button" className="bank-field" onClick={() => onPickPartner(index)} disabled={!editable} title="Transportatorul sau declarantul vamal">
                    <span>{nameOf(row.partner) ?? "Alege agentul"}</span><span aria-hidden="true">…</span>
                  </button>
                </td>
                <td><input aria-label="Suma cheltuielii" type="number" min="0" step="0.01" value={row.amount ?? ""} onChange={(e) => put(index, { amount: e.target.value })} disabled={!editable} /></td>
                <td><input aria-label="Pentru ce" maxLength={50} placeholder={COST_KINDS.find(([code]) => code === row.kind)?.[1]} value={row.note ?? ""} onChange={(e) => put(index, { note: e.target.value })} disabled={!editable} /></td>
                {editable && <td><button type="button" className="link" title="Scoate cheltuiala" onClick={() => drop(index)}>×</button></td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {editable && <button type="button" onClick={add}>+ Cheltuială</button>}
      <p className="muted wide">
        {total > 0
          ? `Total ${money(total)} lei${goods > 0 ? `, adică ${(Math.round((total / goods) * 1000) / 10).toLocaleString("ro-MD")}% peste marfă` : ""}. `
          : ""}
        Sumele sunt în lei, fără TVA. La înregistrare se împart pe rânduri după valoare și intră în costul mărfii; fiecare devine
        datorie către agentul ei (se vede în fila „Istoric”). În 1C pleacă „Дополнительные расходы” legat de intrare, pe contul 539.3.
      </p>
    </fieldset>
  );
}
