import React, { useEffect, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { when } from "../../lib/device.js";
import { shownDate } from "../../lib/dateText.js";
import { money } from "../../lib/format.js";
import { marketGap, newPrice } from "./priceRules.js";

const STATE = { auto: "același produs", confirmed: "confirmat de tine", doubt: "de confirmat", refused: "nu e produsul nostru", other: "alt produs" };

/* Prețurile unui produs la concurenți: fiecare pagină găsită, cu prețul, stocul și data citirii.
   „Este produsul” și „Nu este” rămân ținute minte la citirile următoare. */
export function CompetitorDialog({ product, price, editable, onClose, onChanged, onSetPrice, setLabel = "Pune acest preț ca preț Retail al produsului" }) {
  const [under, setUnder] = useState(10);
  const [offers, setOffers] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const load = () => request(`/api/competitors/${product.id}/`).then((data) => setOffers(data.offers)).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [product.id]);

  const look = async () => {
    setBusy(true);
    setError("");
    try {
      const data = await request(`/api/competitors/${product.id}/`, { method: "POST" });
      setOffers(data.offers);
      const blocked = data.result.blocked.length ? ` ${data.result.blocked.length} site-uri au refuzat citirea.` : "";
      setNote(data.result.read ? `${data.result.read} pagini citite acum.${blocked}` : `Nicio pagină găsită pentru acest produs în listele site-urilor.${blocked}`);
      onChanged?.();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  const decide = async (offer, state) => {
    try {
      await request(`/api/competitors/offers/${offer.id}/`, { method: "PATCH", body: { state } });
      await load();
      onChanged?.();
    } catch (e) {
      setError(e.message);
    }
  };
  const shown = (offers ?? []).filter((offer) => ["auto", "confirmed"].includes(offer.state) && !offer.gone && offer.price);
  const best = shown.filter((offer) => offer.in_stock).sort((a, b) => Number(a.price) - Number(b.price))[0];

  return (
    <Dialog
      title="Prețuri la concurenți" subtitle={`${product.code} · ${product.name}`} size="incoming" onClose={onClose}
      footer={(
        <>
          <span className="muted">{note}</span><span className="spacer" />
          <button type="button" disabled={busy} onClick={look} title="Citește acum paginile acestui produs de pe site-urile urmărite">{busy ? "Se citește…" : "Caută acum"}</button>
          <button type="button" className="primary" onClick={onClose}>Închide</button>
        </>
      )}
    >
      {error && <p className="error" role="alert">{error}</p>}
      <dl className="incoming-facts">
        <div><dt>Prețul nostru</dt><dd>{Number(price) ? `${money(price)} lei` : "fără preț"}</dd></div>
        <div><dt>Cel mai mic, cu stoc</dt><dd>{best ? `${money(best.price)} lei · ${best.site_title}` : "—"}</dd></div>
        <div><dt>Diferența</dt><dd>{best && marketGap(price, best.price) != null ? `${marketGap(price, best.price) > 0 ? "+" : ""}${marketGap(price, best.price)}%` : "—"}</dd></div>
        {best && editable && onSetPrice && (() => {
          const next = newPrice({ kind: "market", value: under }, product, best.price);
          return (
            <div className="end under-market">
              <label className="row">Sub piață cu
                <input type="number" min="0" step="1" aria-label="Lei sub cel mai mic preț" value={under} onChange={(e) => setUnder(e.target.value)} />lei
              </label>
              <button type="button" className="primary" disabled={next == null || next === Number(price)} onClick={() => onSetPrice(next)} title={setLabel}>
                Pune prețul {next == null ? "" : `${money(next)} lei`}
              </button>
            </div>
          );
        })()}
      </dl>
      <div className="scroll fill">
        <table className="plain-table competitor-offers">
          <thead><tr><th>Site</th><th>Cum scrie la ei</th><th className="num">Preț</th><th>Stoc</th><th>Potrivire</th><th>Citit</th><th>Ce faci</th></tr></thead>
          <tbody>
            {(offers ?? []).map((offer) => (
              <tr key={offer.id} className={offer.gone || ["refused", "other"].includes(offer.state) ? "muted" : ""}>
                <td>{offer.site_title}</td>
                <td>
                  <a href={offer.url} target="_blank" rel="noreferrer noopener" title="Deschide pagina în altă filă">{offer.name || offer.url}</a>
                  {offer.note && <small className="offer-note">{offer.note}. Deschide pagina și confirmă.</small>}
                </td>
                <td className="num strong">
                  {offer.price ? `${money(offer.price)}${offer.currency === "MDL" ? "" : ` ${offer.currency}`}` : "—"}
                  {offer.previous && Number(offer.previous.price) !== Number(offer.price) && (
                    <small
                      className={Number(offer.price) < Number(offer.previous.price) ? "price-down" : "price-up"}
                      title={(offer.history ?? []).map((row) => `${shownDate(row.at)}: ${money(row.price)}${row.in_stock ? "" : ", fără stoc"}`).join("; ")}
                    >
                      {Number(offer.price) < Number(offer.previous.price) ? "↓" : "↑"} era {money(offer.previous.price)} · {shownDate(offer.previous.at)}
                    </small>
                  )}
                </td>
                <td>{offer.gone ? "pagina a dispărut" : offer.in_stock ? "în stoc" : "fără stoc"}</td>
                <td><span className={`match-tag m-${offer.state === "doubt" ? "proposed" : ["auto", "confirmed"].includes(offer.state) ? "known" : "none"}`}>{STATE[offer.state] ?? offer.state}</span></td>
                <td>{offer.seen ? when(offer.seen) : "—"}</td>
                <td className="row-actions">
                  {editable && offer.state !== "confirmed" && <button type="button" className="link" onClick={() => decide(offer, "confirmed")}>Este produsul</button>}
                  {editable && offer.state !== "refused" && <button type="button" className="link" onClick={() => decide(offer, "refused")}>Nu este</button>}
                </td>
              </tr>
            ))}
            {offers && !offers.length && <tr><td colSpan={7} className="muted">Nicio pagină găsită încă. „Caută acum” citește paginile acestui produs; lista site-urilor se reface în fiecare noapte.</td></tr>}
            {!offers && !error && <tr><td colSpan={7} className="muted">Se încarcă…</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="muted list-foot">Prețurile sunt cele afișate public pe site, fără reducerile din coș. Site-urile urmărite: Ultra, Xstore, Atehno, Nanoteh, Neo Computer.</p>
    </Dialog>
  );
}

const RULES = [["cost", "Cost mediu + %"], ["market", "Cel mai mic concurent − lei"], ["percent", "Prețul de acum ± %"]];

/* Schimbarea prețului Retail la mai multe produse deodată: alegi regula, vezi prețul vechi și cel nou, apoi salvezi. */
export function BulkPrices({ products, markets, onClose, onSave }) {
  const [rule, setRule] = useState({ kind: "cost", value: 20, nine: false });
  const [busy, setBusy] = useState(false);
  const rows = products.map((product) => ({ product, next: newPrice(rule, product, markets[product.id]) }));
  // Se arata primele 300 de randuri; regula se aplica tuturor.
  const shownRows = rows.slice(0, 300);
  const ready = rows.filter((row) => row.next != null && row.next !== Number(product0(row.product)));
  const apply = async () => {
    setBusy(true);
    await onSave(ready.map((row) => [row.product, String(row.next)]));
    setBusy(false);
  };
  return (
    <Dialog
      title={`Schimbă prețul Retail la ${products.length} produse`} size="incoming" onClose={onClose} dirty={false}
      footer={(
        <>
          <span className="muted">{ready.length} se schimbă · {rows.length - ready.length} rămân cum sunt</span><span className="spacer" />
          <button type="button" onClick={onClose}>Anulează</button>
          <button type="button" className="primary" disabled={!ready.length || busy} onClick={apply}>{busy ? "Se salvează…" : `Salvează ${ready.length} prețuri`}</button>
        </>
      )}
    >
      <div className="tools">
        <select aria-label="Regula" value={rule.kind} onChange={(e) => setRule({ ...rule, kind: e.target.value, value: e.target.value === "market" ? 10 : e.target.value === "cost" ? 20 : -5 })}>
          {RULES.map(([code, title]) => <option key={code} value={code}>{title}</option>)}
        </select>
        <label className="row">{rule.kind === "market" ? "lei sub piață" : "procente"}
          <input type="number" step="0.5" aria-label="Valoarea regulii" value={rule.value} onChange={(e) => setRule({ ...rule, value: e.target.value })} />
        </label>
        <label className="check"><input type="checkbox" checked={rule.nine} onChange={(e) => setRule({ ...rule, nine: e.target.checked })} />Rotunjește la 9</label>
      </div>
      <div className="scroll fill">
        <table className="plain-table">
          <thead><tr><th>Cod</th><th>Produs</th><th className="num">Cost mediu</th><th className="num">Concurenți</th><th className="num">Preț acum</th><th className="num">Preț nou</th><th className="num">Adaos nou</th></tr></thead>
          <tbody>
            {shownRows.map(({ product, next }) => (
              <tr key={product.id} className={next == null ? "muted" : ""}>
                <td>{product.code}</td><td>{product.name}</td>
                <td className="num">{product.avg_cost == null ? "—" : money(product.avg_cost)}</td>
                <td className="num">{markets[product.id] ? money(markets[product.id]) : "—"}</td>
                <td className="num">{money(product.sale_price)}</td>
                <td className="num strong">{next == null ? "fără date pentru regulă" : money(next)}</td>
                <td className={`num ${next != null && Number(product.avg_cost) && next < Number(product.avg_cost) ? "minus" : ""}`}>
                  {next != null && Number(product.avg_cost) ? `${Math.round(((next - Number(product.avg_cost)) / Number(product.avg_cost)) * 100)}%` : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > shownRows.length && <p className="notice">Se văd primele {shownRows.length} din {rows.length} produse; regula se aplică tuturor celor {rows.length}.</p>}
      <p className="muted list-foot">Se schimbă doar prețul Retail. Grilele calculate din reducere îl urmează; prețurile fixate pe grile rămân. Produsele cu preț în valută nu intră aici.</p>
    </Dialog>
  );
}

const product0 = (product) => product.sale_price;
