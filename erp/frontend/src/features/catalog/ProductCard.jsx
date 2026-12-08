import React from "react";
import { useList } from "../../hooks/useList.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { dayOrDash as day } from "../../lib/dateText.js";

const qty = (value) => Number(value ?? 0).toLocaleString("ro-MD", { maximumFractionDigits: 3 });

/* Documentele care pornesc din fisa, cu produsul pe primul rand. */
const LINKS = [["receipt", "Intrare marfă"], ["invoice", "Factură"], ["reservation", "Rezervare"], ["transfer", "Transfer"]];

/* Fisa produsului: stocul si disponibilul, toate miscarile cu soldul, seriile, rezervarile, ultima intrare si marja. */
export function ProductCard({ productId }) {
  const refs = useRefs();
  const { rows: card, error } = useList(`/api/products/${productId}/card/`, refs.version);
  if (!card?.id) return <section className="content full">{error && <p className="error">{error}</p>}</section>;
  const title = (code) => refs.types.find((t) => t.code === code)?.title ?? code;
  const below = card.min_stock != null && Number(card.available) < Number(card.min_stock);
  const withCost = card.moves.some((m) => "cost" in m);
  return (
    <section className="content full client-card product-card">
      {error && <p className="error" role="alert">{error}</p>}
      <div className="tools">
        {LINKS.filter(([code]) => refs.me?.documents?.includes(code)).map(([code, title]) => (
          <button key={code} type="button" onClick={() => refs.openDocument(code, null, { lines: [{ product: card.id }] })}>{title}</button>
        ))}
        <span className="sep" />
        <button type="button" onClick={() => refs.actions.prices()}>Prețuri</button>
        <button type="button" onClick={() => refs.actions.serials()}>Registrul seriilor</button>
      </div>
      <div className="alert-cards">
        <div className="alert-card">
          <span>Stoc</span><strong>{qty(card.stock)} <small>{card.unit}</small></strong>
          <span className="muted">{card.places.map((p) => `${p.warehouse}: ${qty(p.qty)}`).join(" · ") || "nu este pe stoc"}</span>
        </div>
        <div className={`alert-card ${below ? "old" : ""}`}>
          <span>Disponibil</span><strong>{qty(card.available)}</strong>
          <span className="muted">rezervat {qty(card.reserved)}{card.min_stock != null ? ` · minim ${qty(card.min_stock)}` : ""}</span>
        </div>
        {card.onec && (
          <div className="alert-card">
            <span>În contabilitatea 1C</span><strong>{qty(card.onec.qty)} <small>{card.unit}</small></strong>
            <span className="muted">
              {card.onec.cost_vat != null ? `${money(card.onec.cost_vat)} lei/buc cu TVA · ${money(card.onec.value_vat)} lei` : "contul 217"}
            </span>
          </div>
        )}
        {card.last_in && (
          <div className="alert-card">
            <span>Ultima intrare</span><strong>{money(card.last_in.price)} <small>lei cu TVA</small></strong>
            <span className="muted">{day(card.last_in.date)} · {card.last_in.vendor || "—"}</span>
          </div>
        )}
        {card.margin && (
          <div className="alert-card">
            <span>Marja la vânzare, tot istoricul</span><strong>{money(card.margin.margin)} <small>lei</small></strong>
            <span className="muted">{card.margin.percent != null ? `${card.margin.percent}% din ${money(card.margin.revenue)} lei vânzări` : "nicio vânzare"}</span>
          </div>
        )}
        <div className="alert-card">
          <span>{card.code}</span><span>{card.tracks_serials ? "Cu evidență pe serii" : "Fără serii"}</span>
          <span className="muted">{card.warranty_months ? `Garanție ${card.warranty_months} luni` : "Fără garanție"}</span>
        </div>
      </div>
      <div className="client-grid">
        <section className="panel">
          <h3>Mișcări</h3>
          <div className="scroll">
            <table>
              <thead><tr><th>Data</th><th>Document</th><th>Partener</th><th>Depozit</th><th className="num">Cantitate</th><th className="num">Sold</th>{withCost && <th className="num">Cost</th>}</tr></thead>
              <tbody>
                {[...card.moves].reverse().map((m) => (
                  <tr key={`${m.document}-${m.warehouse}`} onDoubleClick={() => refs.openDocument(m.doc_type, m.document)}>
                    <td>{day(m.date)}</td>
                    <td>{title(m.doc_type)} {m.number}</td>
                    <td>{m.partner || "—"}</td>
                    <td>{m.warehouse}</td>
                    <td className={`num ${Number(m.qty) < 0 ? "out" : "in"}`}>{Number(m.qty) > 0 ? "+" : ""}{qty(m.qty)}</td>
                    <td className="num">{qty(m.balance)}</td>
                    {withCost && <td className="num">{money(m.cost)}</td>}
                  </tr>
                ))}
                {!card.moves.length && <tr><td colSpan="7" className="muted">Nicio mișcare de stoc.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
        <section className="panel">
          <h3>Rezervări</h3>
          <ul className="contacts">
            {card.reservations.map((r) => (
              <li key={r.document}>
                <button type="button" className="link" onClick={() => refs.openDocument("reservation", r.document)}>{r.number}</button>
                <span>{r.partner || "—"} · {qty(r.qty)} buc{r.due_date ? ` · până la ${day(r.due_date)}` : ""}</span>
              </li>
            ))}
            {!card.reservations.length && <li className="muted">Nimic rezervat.</li>}
          </ul>
          {card.tracks_serials && (
            <>
              <h3>Serii</h3>
              <div className="scroll">
                <table>
                  <thead><tr><th>Seria</th><th>Stare</th><th>Depozit</th></tr></thead>
                  <tbody>
                    {card.serials.map((s) => <tr key={s.number}><td>{s.number}</td><td>{s.status}</td><td>{s.warehouse}</td></tr>)}
                    {!card.serials.length && <tr><td colSpan="3" className="muted">Nicio serie.</td></tr>}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      </div>
    </section>
  );
}
