import React, { useState } from "react";
import { useList } from "../../hooks/useList.js";
import { money } from "../../lib/format.js";

const MONTHS = ["ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "noi", "dec"];
const label = (key) => `${MONTHS[Number(key.slice(5, 7)) - 1]} ${key.slice(2, 4)}`;

/* Bilantul managerial lunar: marja bruta, alte venituri, cheltuieli OPEX, profit net real. */
export function PnlReport() {
  const [year, setYear] = useState(new Date().getFullYear());
  const { rows: data, error } = useList(`/api/reports/pnl/?year=${year}`);
  const months = data.months ?? [];
  const totals = data.totals ?? {};
  const categories = data.categories ?? [];
  const line = (title, key, tone = "") => (
    <tr className={tone}>
      <th scope="row">{title}</th>
      {months.map((m) => <td key={m.month} className={`num ${Number(m[key]) < 0 ? "negative" : ""}`}>{money(m[key])}</td>)}
      <td className={`num total ${Number(totals[key]) < 0 ? "negative" : ""}`}>{money(totals[key])}</td>
    </tr>
  );
  return (
    <section className="content full">
      <div className="tools">
        <button type="button" onClick={() => setYear(year - 1)} aria-label="Anul anterior">‹</button>
        <strong>{year}</strong>
        <button type="button" onClick={() => setYear(year + 1)} aria-label="Anul următor">›</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="alert-cards">
        <div className="alert-card"><span>Marjă brută</span><strong>{money(totals.gross)} <small>lei</small></strong></div>
        <div className="alert-card"><span>Cheltuieli OPEX</span><strong>{money(totals.opex)} <small>lei</small></strong></div>
        <div className={`alert-card ${Number(totals.net) < 0 ? "dead" : "ok"}`}><span>Profit net real</span><strong>{money(totals.net)} <small>lei</small></strong></div>
      </div>
      <div className="scroll fill">
        <table className="pnl">
          <thead><tr><th></th>{months.map((m) => <th key={m.month} className="num">{label(m.month)}</th>)}<th className="num">Total</th></tr></thead>
          <tbody>
            {line("Vânzări fără TVA", "revenue")}
            {line("Costul mărfii vândute", "cost")}
            {line("Marjă brută", "gross", "subtotal")}
            {line("Alte venituri", "other_income")}
            {categories.map((name) => (
              <tr key={name} className="detail">
                <th scope="row">{name}</th>
                {months.map((m) => <td key={m.month} className="num">{m.expenses[name] ? money(m.expenses[name]) : ""}</td>)}
                <td className="num total">{money(totals.expenses?.[name])}</td>
              </tr>
            ))}
            {line("Cheltuieli OPEX", "opex", "subtotal")}
            {line("Profit net real", "net", "grand")}
            {!months.length && <tr><td colSpan="2" className="muted">Nicio mișcare în {year}.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="muted list-foot">Profit net = marja brută din vânzări + alte venituri − cheltuielile pe articole (chirie, bancă, utilități, logistică…). Cheltuielile se iau la data plății.</p>
    </section>
  );
}
