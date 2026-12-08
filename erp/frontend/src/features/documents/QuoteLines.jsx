import React from "react";
import { longPress } from "../../components/ContextMenu.jsx";
import { shownDate } from "../../lib/dateText.js";
import { money } from "../../lib/format.js";
import { percentOf, specialFrom } from "./quoteLines.js";

/* Randurile ofertei si ale contului de plata: Cod, Produs, Cantitate, U/m, Pret (de lista, adus din piata), Red. %,
   Pret special (din el se face suma), Suma; la cerere Stoc, Cost (cost, castig, adaos) si 1C, plus coloanele proprii.
   Reducerea si pretul special se scriu oricare din ele. Clic pe antet ordoneaza randurile. */
const sortable = (key, title, sort, onSort, className = "", hint = "") => (
  <th
    key={key} className={`${className} sortable`} title={hint || `Ordonează rândurile după ${title}`} aria-sort={sort.key === key ? (sort.dir === "desc" ? "descending" : "ascending") : undefined}
    onClick={() => onSort(key)}
  >
    {title}{sort.key === key ? (sort.dir === "desc" ? " ▼" : " ▲") : ""}
  </th>
);

const lastText = (last) => {
  const part = (label, item) => (item ? `${label} ${money(item.price)} (${item.number}, ${shownDate(item.date)})` : "");
  return [part("oferit", last?.offered), part("vândut", last?.sold)].filter(Boolean).join(" · ");
};

// Sub Pretul special: ce a primit clientul ultima data (intai vanzarea, altfel oferta); totul in titlu.
const lastShort = (last) => (last?.sold ? `vândut ${money(last.sold.price)}` : last?.offered ? `oferit ${money(last.offered.price)}` : "");

export function QuoteLines({
  lines, sums, rows, picked, setLine, editable, productOf, onProduct, onAdd, onMenu, chosen, onPick, currency = "", market = {},
  last = {}, show = {}, own = [], sort = {}, onSort, onMarket,
}) {
  const field = (value, label, onChange, extra = {}) => (
    <input aria-label={label} type="number" min="0" value={value ?? ""} disabled={!editable} onChange={(e) => onChange(e.target.value)} {...extra} />
  );
  const setList = (i, value) => {
    const line = lines[i];
    const percent = line.pct ?? percentOf(line.list_price, line.price);
    setLine(i, { list_price: value, price: specialFrom(value, percent) });
  };
  const head = (key, title, className, hint) => sortable(key, title, sort, onSort, className, hint);
  return (
    <table className="lines trade quote">
      <thead>
        <tr>
          <th>Nr.</th>
          {head("code", "Cod", "c-code")}
          {head("name", "Produs", "c-name")}
          {head("qty", "Cantitate", "num c-qty")}
          <th className="c-unit">U/m</th>
          {show.stock && head("here", "Stoc aici", "num c-qty", "Câte sunt în depozitul ofertei")}
          {show.stock && head("stock", "Stoc total", "num c-qty", "Câte sunt în toate depozitele")}
          {show.onec && head("onec_qty", "Stoc 1C", "num c-qty", "Cantitatea din contabilitatea 1C")}
          {head("list_price", `Preț${currency ? `, ${currency}` : ""}`, "num c-price", "Prețul de listă, cu TVA: adus din piață (cel mai mic concurent minus regula) sau din fișă. Sub el: cel mai mic concurent")}
          {head("pct", "Red. %", "num c-cut", "Reducerea față de Preț; scrie fie reducerea, fie Prețul special")}
          {head("price", "Preț special", "num c-price", "Prețul pentru acest client; din el se face suma")}
          {currency && <th className="num c-sum">Suma, {currency}</th>}
          {head("sum", `Suma${currency ? ", lei" : ""}`, "num c-sum")}
          {show.cost && head("cost", "Cost", "num c-sum", "Costul mediu al unei unități, cu TVA")}
          {show.cost && head("profit", "Câștig", "num c-sum", "Suma minus costul rândului")}
          {show.cost && head("margin", "Adaos %", "num c-cut", "Câștigul față de cost, în procente (ca în Prețuri)")}
          {own.map((column) => head(column.key, column.title, "num c-sum"))}
        </tr>
      </thead>
      <tbody>
        {lines.map((item, i) => {
          const product = productOf(item.product);
          const found = market[String(item.product)];
          const row = rows[i] ?? {};
          const under = row.cost != null && row.price && row.qty && sums[i]?.gross / row.qty < row.cost;
          const lastSeen = lastText(last[String(item.product)]);
          const floor = found?.source === "floor" && Number(found.price) === Number(item.list_price);
          const hint = found
            ? `Cel mai mic preț: ${found.site_title} ${money(found.market)}${found.in_stock ? "" : " (fără stoc)"}${found.cost ? ` · cost ${money(found.cost)}` : ""}${floor ? " · prețul a rămas la costul plus adaosul minim" : ""}`
            : "";
          return (
            <tr
              key={i} data-line={i} className={picked === i || (chosen?.size > 1 && chosen.has(i)) ? "picked" : ""}
              onMouseDown={(e) => { if (e.shiftKey) e.preventDefault(); }}
              onClick={(e) => onPick(e, i)}
              onContextMenu={(e) => { e.stopPropagation(); onMenu(e, i); }} {...longPress((e) => onMenu(e, i))}
            >
              <td>{i + 1}</td>
              <td className="code">{product?.code ?? ""}</td>
              <td className="product">
                {editable
                  ? <button type="button" className="product-field" title={product?.name ?? "Schimbă produsul din nomenclator"} onClick={() => onProduct(i)}><span>{product?.name ?? "Alege produsul"}</span><span aria-hidden="true">…</span></button>
                  : <span title={product?.name}>{product?.name ?? item.product_name ?? ""}</span>}
              </td>
              <td>{field(item.qty, "Cantitate", (value) => setLine(i, { qty: value }), { step: "0.001", min: "0.001" })}</td>
              <td>{product?.unit || "buc"}</td>
              {show.stock && <td className={`num${row.here != null && row.here < row.qty ? " minus" : ""}`}>{row.here ?? "—"}</td>}
              {show.stock && <td className="num">{row.stock ?? "—"}</td>}
              {show.onec && <td className="num">{row.onec_qty ?? "—"}</td>}
              <td className="quote-price">
                {field(item.list_price, "Preț", (value) => setList(i, value), { step: "0.01" })}
                {item.product && (found && onMarket
                  ? <button type="button" className={`price-source link${floor ? " floor" : ""}`} title={`${hint}. Clic: prețurile la concurenți`} onClick={(e) => { e.stopPropagation(); onMarket(i); }}>{found.site_title} {money(found.market)}{floor ? " · adaos minim" : ""}</button>
                  : <small className={`price-source${!found && !Number(item.list_price) ? " none" : ""}`} title={hint}>{found ? `piață ${money(found.market)}` : Number(item.list_price) ? "din fișă" : "fără preț în fișă"}</small>)}
              </td>
              <td>{field(item.pct ?? percentOf(item.list_price, item.price), "Reducere", (value) => setLine(i, { pct: value, price: specialFrom(item.list_price, value) }), { step: "0.5", max: "100", placeholder: "%" })}</td>
              <td className={`quote-price${under ? " under" : ""}`} title={under ? "Prețul special e sub cost" : lastSeen ? `Clientul a primit: ${lastSeen}` : undefined}>
                {field(item.price, "Preț special", (value) => setLine(i, { price: value, pct: undefined }), { step: "0.01" })}
                {under ? <small className="price-source none">sub cost</small> : lastSeen ? <small className="price-source">{lastShort(last[String(item.product)])}</small> : null}
              </td>
              {currency && <td className="num">{money(sums[i]?.foreign)}</td>}
              <td className="num strong">{money(sums[i]?.gross)}</td>
              {show.cost && <td className="num">{row.cost == null ? "—" : money(row.cost)}</td>}
              {show.cost && <td className={`num${row.profit < 0 ? " minus" : ""}`}>{row.profit == null ? "—" : money(row.profit)}</td>}
              {show.cost && <td className={`num${row.margin < 0 ? " minus" : ""}`}>{row.margin == null ? "—" : `${row.margin}%`}</td>}
              {own.map((column) => <td key={column.key} className="num">{column.render(row)}</td>)}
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
