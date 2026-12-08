import { DateInput } from "../../components/DateInput.jsx";
import React, { useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { useList } from "../../hooks/useList.js";
import { money, today } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { realWarehouses } from "../setup/Warehouses.jsx";
import { shownDate as day } from "../../lib/dateText.js";

const qty = (value) => Number(value ?? 0).toLocaleString("ro-MD", { maximumFractionDigits: 3 });
const zero = (value) => (Number(value) ? qty(value) : "");

/** Inceputul anului curent, ca perioada propusa. */
export function startOfYear(date = today()) {
  return `${String(date).slice(0, 4)}-01-01`;
}

/** Miscarea produsului, ca „Движение товара” (F6) din TN: sold initial, fiecare document cu intrarea,
    iesirea si soldul dupa el, apoi soldul final. Dublu-clic pe un rand deschide documentul. */
export function ProductMovement({ product, onClose }) {
  const refs = useRefs();
  const [from, setFrom] = useState(startOfYear());
  const [to, setTo] = useState(today());
  const [warehouse, setWarehouse] = useState("");
  const params = new URLSearchParams();
  if (from) params.set("date_from", from);
  if (to) params.set("date_to", to);
  if (warehouse) params.set("warehouse", warehouse);
  const { rows: data, error } = useList(`/api/products/${product.id}/movement/?${params}`, refs.version);
  const ready = data && data.product === product.id;
  const withCost = ready && data.opening.value !== undefined;
  const title = (code) => refs.types.find((t) => t.code === code)?.title ?? code;

  return (
    <Dialog
      title="Mișcarea produsului"
      subtitle={`${product.code ? `${product.code} · ` : ""}${product.name}`}
      size="wide movement"
      onClose={onClose}
      footer={<button type="button" className="primary" onClick={onClose}>Închide</button>}
    >
      <div className="tools movement-tools">
        <label className="row">De la<DateInput value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="row">până la<DateInput value={to} onChange={(e) => setTo(e.target.value)} /></label>
        <label className="row">Depozit
          <select value={warehouse} onChange={(e) => setWarehouse(e.target.value)}>
            <option value="">Toate</option>
            {realWarehouses(refs.warehouses).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
        </label>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {ready && (
        <div className="scroll movement-list">
          <table>
            <thead>
              <tr>
                <th>Data</th><th>Document</th><th>Partener</th><th>Depozit</th>
                <th className="num">Intrare</th><th className="num">Ieșire</th><th className="num">Sold</th>
                {withCost && <><th className="num">Cost</th><th className="num">Valoare</th></>}
              </tr>
            </thead>
            <tbody>
              <tr className="movement-edge">
                <td colSpan="6">Sold la {day(from) || "început"}</td><td className="num">{qty(data.opening.qty)}</td>
                {withCost && <><td /><td className="num">{money(data.opening.value)}</td></>}
              </tr>
              {data.rows.map((row) => (
                <tr key={`${row.document}-${row.warehouse}`} onDoubleClick={() => refs.openDocument(row.doc_type, row.document)} title="Dublu-clic deschide documentul">
                  <td>{day(row.date)}</td>
                  <td>{title(row.doc_type)} {row.number}</td>
                  <td>{row.partner || "—"}</td>
                  <td>{row.warehouse}</td>
                  <td className="num in">{zero(row.in)}</td>
                  <td className="num out">{zero(row.out)}</td>
                  <td className="num">{qty(row.balance)}</td>
                  {withCost && <><td className="num">{money(row.cost)}</td><td className="num">{money(row.value)}</td></>}
                </tr>
              ))}
              {!data.rows.length && <tr><td colSpan={withCost ? 9 : 7} className="muted">Nicio mișcare în perioada aleasă.</td></tr>}
              <tr className="movement-edge">
                <td colSpan="4">Sold la {day(to) || "azi"}</td>
                <td className="num">{qty(data.in)}</td><td className="num">{qty(data.out)}</td><td className="num">{qty(data.closing.qty)}</td>
                {withCost && <><td /><td className="num">{money(data.closing.value)}</td></>}
              </tr>
            </tbody>
          </table>
        </div>
      )}
      {!ready && !error && <p className="muted">Se încarcă…</p>}
    </Dialog>
  );
}
