import React from "react";
import { longPress } from "../../components/ContextMenu.jsx";
import { money } from "../../lib/format.js";
import { lineProfit, unitCost } from "./lines.js";
import { hasCosts } from "./serialCosts.js";
import { shownDate as day } from "../../lib/dateText.js";


/* Randurile unei intrari sau iesiri, cu coloanele din TN. Pretul este cu TVA inclus. */
/* Coloanele care se pot ascunde cu clic dreapta pe antet. */
export const OPTIONAL_COLUMNS = [["unit", "UM"], ["discount", "Red. %"], ["vat_rate", "TVA %"], ["vat", "TVA"], ["warranty", "Garanție"], ["note", "Notă"]];

export function TradeLines({ docType, lines, sums, picked, setPicked, setLine, editable, productOf, onProduct, onAdd, margins, showCost, showLast = false, serials = [], showAccounts = false, defaultAccount = "", onMenu, openDocument, currency = "", chosen, onPick, hidden = [], onHead }) {
  const anySerials = serials.some(Boolean);
  const show = (key) => !hidden.includes(key);
  const isReceipt = docType === "receipt";
  const number = (index, field, label, extra = {}) => (
    <input
      aria-label={label} type="number" min="0" value={lines[index][field] ?? ""} disabled={!editable}
      onChange={(e) => setLine(index, { [field]: e.target.value })} {...extra}
    />
  );
  return (
    <table className="lines trade">
      <thead onContextMenu={onHead ? (e) => { e.stopPropagation(); onHead(e); } : undefined}>
        <tr>
          <th>Nr.</th><th>Cod</th><th>Produs</th>
          <th className="num">Cantitate</th>{show("unit") && <th>UM</th>}
          {anySerials && <th className="num" title="Câte serii sunt scrise din câte bucăți are rândul">Serii</th>}
          <th className="num" title={`Prețul unei unități${currency ? ` în ${currency}` : ""}, cu TVA inclus`}>Preț{currency ? `, ${currency}` : ""}</th>
          {!isReceipt && show("discount") && <th className="num" title={docType === "offer" ? "Reducere pe rând, în procente; pe oferta tipărită apare ca „Preț special”" : "Reducere pe rând, în procente"}>Red. %</th>}
          {currency && <th className="num" title={`Totalul rândului în ${currency}`}>Total, {currency}</th>}
          <th className="num" title="Totalul rândului în lei, cu TVA inclus">Total{currency ? ", lei" : ""}</th>
          {show("vat_rate") && <th className="num">TVA %</th>}{show("vat") && <th className="num" title="TVA cuprins în total">TVA</th>}
          {margins && <><th title="Intrarea din care a venit marfa">Lot</th><th className="num" title="Costul real al mărfii vândute, cu TVA">Cost</th><th className="num" title="Vânzarea minus costul, ambele cu TVA">Marjă</th></>}
          {!margins && showCost && <><th className="num" title="Costul mediu din stoc, cu TVA; devine exact la înregistrare">Cost ≈</th><th className="num" title="Vânzarea minus costul estimat">Profit ≈</th></>}
          {show("warranty") && <th className="num" title="Luni de garanție; gol = garanția produsului">Garanție</th>}
          {isReceipt && showLast && <th className="num" title="Prețul de pe ultima intrare a produsului, cu TVA">Ultimul preț de achiziție</th>}
          {showAccounts && <th className="num" title="Contul de debit al rândului în 1C; gol = contul din setările contabile ale documentului">Cont</th>}
          {!isReceipt && show("note") && <th>Notă</th>}
        </tr>
      </thead>
      <tbody>
        {lines.map((item, i) => {
          const product = productOf(item.product);
          const margin = margins?.[String(item.id)];
          const cost = unitCost(product);
          const profit = lineProfit(item, product);
          return (
            <tr
              key={i} data-line={i} className={picked === i || (chosen?.size > 1 && chosen.has(i)) ? "picked" : ""}
              onMouseDown={(e) => { if (e.shiftKey) e.preventDefault(); }}
              onClick={(e) => (onPick ? onPick(e, i) : setPicked(i))}
              onContextMenu={(e) => { e.stopPropagation(); onMenu(e, i); }} {...longPress((e) => onMenu(e, i))}
            >
              <td>{i + 1}</td>
              <td className="code">{product?.code ?? ""}</td>
              <td className="product">
                {editable
                  ? <button type="button" className="product-field" title="Schimbă produsul din nomenclator" onClick={() => onProduct(i)}><span>{product?.name ?? "Alege produsul"}</span><span aria-hidden="true">…</span></button>
                  : product?.name ?? item.product_name ?? ""}
              </td>
              <td>{number(i, "qty", "Cantitate", { step: "0.001", min: "0.001", className: "narrow" })}</td>
              {show("unit") && <td>{product?.unit ?? ""}</td>}
              {anySerials && <td className={`num serial-state s-${serials[i]?.state ?? "none"}`}>{serials[i] ? `${serials[i].count} / ${serials[i].wanted}` : ""}</td>}
              <td>{number(i, "price", "Preț", {
                step: "0.0001",
                // Cu cost pe fiecare serie, pretul randului e media costurilor; se schimba din lista de serii.
                ...(hasCosts(item.serials, item.costs) ? { disabled: true, title: "Media costurilor pe serii; costul fiecărei serii se scrie în lista de serii" } : {}),
              })}</td>
              {!isReceipt && show("discount") && <td>{number(i, "discount", "Reducere", { step: "0.5", max: "100", className: "narrow" })}</td>}
              {currency && <td className="num">{money(sums[i]?.foreign)}</td>}
              <td className="num strong">{money(sums[i]?.gross)}</td>
              {show("vat_rate") && <td>{number(i, "vat_rate", "TVA", { step: "0.01", className: "narrow" })}</td>}
              {show("vat") && <td className="num">{money(sums[i]?.vat)}</td>}
              {margins && (
                <>
                  <td className="lots">
                    {(margin?.lots ?? []).map((lot) => (
                      <button key={lot.id} type="button" className="link" title={`Deschide intrarea din ${day(lot.date)}`} onClick={() => openDocument("receipt", lot.id)}>{lot.number}</button>
                    ))}
                  </td>
                  <td className="num">{margin ? money(margin.cost) : "—"}</td>
                  <td className={`num ${Number(margin?.margin) < 0 ? "negative" : ""}`}>{margin ? money(margin.margin) : "—"}</td>
                </>
              )}
              {!margins && showCost && (
                <>
                  <td className="num">{cost == null ? "—" : money(cost)}</td>
                  <td className={`num ${profit < 0 ? "negative" : ""}`}>{profit == null ? "—" : money(profit)}</td>
                </>
              )}
              {show("warranty") && <td>{number(i, "warranty_months", "Garanție", { step: "1", className: "narrow", placeholder: product?.warranty_months ?? "—" })}</td>}
              {isReceipt && showLast && <td className="num muted">{product?.last_in_price == null ? "—" : money(product.last_in_price)}</td>}
              {showAccounts && <td><input aria-label="Cont" className="narrow account" value={item.account ?? ""} placeholder={defaultAccount} maxLength={12} inputMode="decimal" onChange={(e) => setLine(i, { account: e.target.value })} disabled={!editable} /></td>}
              {!isReceipt && show("note") && <td><input aria-label="Notă" className="text" value={item.note ?? ""} maxLength={200} onChange={(e) => setLine(i, { note: e.target.value })} disabled={!editable} /></td>}
            </tr>
          );
        })}
        {!lines.length && (
          <tr className="empty">
            <td colSpan="20">
              {editable
                ? <button type="button" className="link" onClick={onAdd}>Adaugă produse (Insert sau clic dreapta)</button>
                : "Documentul nu are produse."}
            </td>
          </tr>
        )}
      </tbody>
    </table>
  );
}
