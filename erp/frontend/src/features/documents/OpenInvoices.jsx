import React, { useEffect, useState } from "react";
import { request } from "../../lib/api.js";
import { shownDate } from "../../lib/dateText.js";
import { money } from "../../lib/format.js";

/* Facturile neplătite ale partenerului, în fereastra de încasare: se vede pentru ce se încasează,
   iar un clic pe factură pune suma rămasă și numărul ei în descriere. */
export function OpenInvoices({ partner, editable, onPick, onOpen }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    setData(null);
    if (!partner) return undefined;
    let alive = true;
    request(`/api/partners/${partner}/open-invoices/`).then((found) => alive && setData(found)).catch(() => alive && setData({ rows: [], total: "0" }));
    return () => { alive = false; };
  }, [partner]);
  if (!partner) return <p className="muted open-invoices">Alege partenerul ca să vezi facturile lui neplătite.</p>;
  if (!data) return <p className="muted open-invoices">Se caută facturile neplătite…</p>;
  if (!data.rows.length) return <p className="muted open-invoices">Partenerul nu are facturi neplătite: încasarea rămâne avans.</p>;
  return (
    <div className="open-invoices">
      <h3>Facturi neplătite <span className="muted">· {money(data.total)} lei în total</span></h3>
      <table>
        <thead><tr><th>Factura</th><th>Data</th><th>Scadența</th><th className="num">Total</th><th className="num">Rămas de plată</th><th></th></tr></thead>
        <tbody>
          {data.rows.map((row) => (
            <tr key={row.id}>
              <td><button type="button" className="link" title="Deschide factura" onClick={() => onOpen?.("invoice", row.id)}>{row.number}</button></td>
              <td>{shownDate(row.date)}</td>
              <td className={row.late_days > 0 ? "minus" : ""}>{row.due_date ? shownDate(row.due_date) : "—"}{row.late_days > 0 && ` · ${row.late_days} zile întârziere`}</td>
              <td className="num">{money(row.total)}</td>
              <td className="num strong">{money(row.left)}</td>
              <td>{editable && <button type="button" onClick={() => onPick(row)} title="Pune suma rămasă și numărul facturii în încasare">Încasează</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {editable && data.rows.length > 1 && <button type="button" className="link" onClick={() => onPick({ left: data.total, number: data.rows.map((row) => row.number).join(", ") })}>Încasează toate: {money(data.total)} lei</button>}
    </div>
  );
}
