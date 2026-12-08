import { useRemembered } from "../../lib/listPrefs.js";
import { Mark, useRowList } from "../../components/RowList.jsx";
import { SortHeader } from "../../components/SortHeader.jsx";
import { useSorted } from "../../lib/sort.js";
import { PriceGrids, PriceHistory } from "./PriceGrids.jsx";
import React, { useDeferredValue, useEffect, useMemo, useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { canSee } from "../../layout/menus.js";
import { changed, gridPrice, leiPrice, markup, priceCurrency } from "./prices.js";
import { QUICK, groupIds, groupOptions, marketGap, passes } from "./priceRules.js";
import { PriceCell } from "./PriceCell.jsx";
import { BulkPrices, CompetitorDialog } from "./Competitors.jsx";
import { when } from "../../lib/device.js";
import { confirmAction } from "../../components/Confirm.jsx";

/* Grilele de pret: Retail pe produs, celelalte calculate din reducere sau fixate pe produs.
   Celula gri = calculata, neagra = fixata. Clic, scrii, Enter salveaza; golita revine la calcul. */
export function Prices() {
  const refs = useRefs();
  const showsCost = Boolean(refs.me?.areas) && canSee(refs.me, "products");
  const [version, setVersion] = useState(0);
  const [query, setQuery] = useState("");
  const [onlyStock, setOnlyStock] = useRemembered("prices", "stock", true);
  const [error, setError] = useState("");
  const [managing, setManaging] = useState(false);
  const [history, setHistory] = useState(null);
  // Se arata 200 de randuri odata: destule pentru lucru, putine cat sa nu sacadeze cautarea.
  const [limit, setLimit] = useState(200);
  const grids = useList("/api/price-lists/", version).rows;
  const editsGrids = refs.me?.areas?.includes("products");
  const loaded = useList("/api/products/?stock=1", version).rows;
  // Lista sta aici ca un pret salvat sa schimbe doar randul lui, fara reincarcarea intregului nomenclator.
  const [products, setProducts] = useState([]);
  useEffect(() => { setProducts(loaded); }, [loaded]);
  const currencies = useList("/api/currencies/").rows;
  const groups = useList("/api/product-groups/").rows;
  const [group, setGroup] = useRemembered("prices", "group", "");
  const [quick, setQuick] = useRemembered("prices", "quick", "");
  const [rates, setRates] = useState({});
  useEffect(() => { request("/api/rates/").then((data) => setRates(data.rates ?? {})).catch(() => setRates({})); }, []);
  // Preturile concurentilor: cel mai mic pret pe produs, citit noaptea de agentul de pe server.
  const [market, setMarket] = useState({ products: {}, sites: [] });
  const [marketVersion, setMarketVersion] = useState(0);
  useEffect(() => { request("/api/competitors/").then(setMarket).catch(() => { /* fara concurenti ecranul merge la fel */ }); }, [marketVersion]);
  const [watching, setWatching] = useState(null);
  const [bulk, setBulk] = useState(null);
  const siteTitle = (code) => market.sites.find((site) => site.code === code)?.title ?? code;
  const marketOf = (product) => market.products[String(product.id)];
  // Pretul nostru in lei, ca sa se compare cu piata si cand e scris in valuta.
  const inLei = (product) => {
    const code = priceCurrency(product, currencies);
    return code ? Number(leiPrice(product.sale_price, code, rates).rate ? leiPrice(product.sale_price, code, rates).price : 0) : Number(product.sale_price);
  };
  const [fixed, setFixed] = useState({});
  useEffect(() => {
    Promise.all(grids.filter((g) => !g.is_default).map((g) => request(`/api/price-lists/${g.id}/prices/`)))
      .then((rows) => setFixed(Object.fromEntries(rows.map((row) => [row.id, row]))))
      .catch((e) => setError(e.message));
  }, [grids]);

  const save = async (product, grid, value) => {
    try {
      setError("");
      await request("/api/prices/", { method: "POST", body: { product: product.id, price_list: grid.id, price: value === "" ? null : value } });
      applyPrices(grid, [[product.id, value]]);
    } catch (e) {
      setError(e.message);
    }
  };
  /* Preturile salvate se pun direct in lista din ecran: Retail pe produs, celelalte grile in preturile lor fixate. */
  const applyPrices = (grid, changes) => {
    const values = new Map(changes.map(([id, value]) => [Number(id), value]));
    if (grid.is_default) {
      setProducts((rows) => rows.map((row) => (values.has(row.id) ? { ...row, sale_price: values.get(row.id) === "" ? "0" : String(values.get(row.id)) } : row)));
      return;
    }
    setFixed((old) => {
      const prices = { ...(old[grid.id]?.prices ?? {}) };
      for (const [id, value] of values) {
        if (value === "" || value == null) delete prices[String(id)];
        else prices[String(id)] = String(value);
      }
      return { ...old, [grid.id]: { ...(old[grid.id] ?? grid), prices } };
    });
  };
  const saveDiscount = async (grid, value, input) => {
    if (!(await confirmAction({
      title: `Schimbi reducerea grilei ${grid.name}?`, message: `Reducerea devine ${value || 0}%: prețurile calculate ale tuturor produselor din grilă se schimbă.`, confirm: "Schimbă",
    }))) {
      if (input) input.value = Number(grid.discount);
      return;
    }
    try {
      await request(`/api/price-lists/${grid.id}/`, { method: "PATCH", body: { discount: value || "0" } });
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e.message);
    }
  };

  // Clic dreapta pe un rand: fisa, istoricul pretului si scoaterea preturilor fixate pe grile.
  // Cautarea asteapta o clipa dupa tastare: literele apar imediat, lista se reface cand te opresti.
  const find = useDeferredValue(query);
  const text = find.trim().toLowerCase();
  const inside = useMemo(() => groupIds(groups, group), [groups, group]);
  const tree = useMemo(() => groupOptions(groups), [groups]);
  const matching = useMemo(() => products
    .filter((p) => !p.disabled && (!onlyStock || Number(p.stock) > 0))
    .filter((p) => !inside || inside.has(p.group))
    .filter((p) => `${p.code} ${p.name}`.toLowerCase().includes(text))
    .map((p) => {
      // Valorile dupa care se sorteaza: adaosul, cel mai mic pret al concurentilor si diferenta fata de el.
      const code = priceCurrency(p, currencies);
      const lei = inLei(p);
      const low = marketOf(p)?.min ?? null;
      return { ...p, price_code: code, price_lei: lei, markup_value: markup(p.sale_price, p.avg_cost, code), market_gap: low ? marketGap(lei, low) : null };
    })
    .filter((p) => passes(quick, p, marketOf(p)?.min, p.price_lei)),
  [products, onlyStock, inside, text, quick, market, rates, currencies]);
  const table = useSorted(matching, "", undefined, "prices");
  const rows = table.rows.slice(0, limit);
  const fixedOn = (product) => grids.filter((g) => !g.is_default && fixed[g.id]?.prices?.[String(product.id)] != null);
  // Clic dreapta pe un rand: fisa, istoricul pretului si scoaterea preturilor fixate pe grile.
  const list = useRowList({
    rows,
    title: "Prețuri",
    open: (product) => refs.actions.productCard(product),
    extra: (product, group) => (group.length > 1 ? [] : [
      { label: "Prețuri la concurenți", onSelect: () => setWatching(product) },
      { label: "Istoricul prețului", onSelect: () => setHistory(product) },
      ...fixedOn(product).map((g) => ({ label: `Revino la calcul pe ${g.name}`, onSelect: () => save(product, g, "") })),
    ]),
  });

  return (
    <section className="content full" onKeyDown={list.keys}>
      <div className="tools prices-tools">
        <input type="search" aria-label="Caută produs" title="Ctrl+F" placeholder="Caută după cod sau denumire" value={query} onChange={(e) => setQuery(e.target.value)} />
        <button
          type="button" className="toggle" aria-pressed={onlyStock} onClick={() => setOnlyStock(!onlyStock)}
          title={onlyStock ? "Se văd doar produsele cu stoc. Apasă ca să le vezi pe toate." : "Se văd toate produsele. Apasă ca să rămână doar cele cu stoc."}
        >
          {onlyStock ? "Doar cu stoc" : "Toate, și fără stoc"}
        </button>
        <select aria-label="Grupă" value={group} onChange={(e) => setGroup(e.target.value)} title={tree.find((g) => String(g.id) === String(group))?.path}>
          <option value="">Toate grupele</option>
          {tree.map((g) => <option key={g.id} value={g.id} title={g.path}>{"\u00a0\u00a0\u00a0".repeat(g.depth)}{g.name}</option>)}
        </select>
        <select aria-label="Filtru rapid" value={quick} onChange={(e) => setQuick(e.target.value)} title="Arată doar produsele care cer atenție la preț">
          {QUICK.map(([code, title]) => <option key={code} value={code}>{title}</option>)}
        </select>
        {editsGrids && (
          <button
            type="button" disabled={!matching.length}
            title="Schimbă prețul Retail după o regulă: la rândurile alese sau, dacă nu e ales niciunul, la toate produsele care trec de filtre"
            onClick={() => setBulk((list.chosen.length > 1 ? list.chosen : table.rows).filter((p) => !p.price_code))}
          >
            Schimbă în grup · {list.chosen.length > 1 ? `${list.chosen.length} alese` : `toate ${matching.length}`}
          </button>
        )}
        {editsGrids && <button type="button" onClick={() => setManaging(true)}>Grile de preț</button>}
      </div>
      {market.running && <p className="notice" role="status">Prețurile concurenților se citesc acum; cifrele se completează pe măsură ce sunt citite.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="scroll fill row-list" {...list.area}>
        <table className="price-grid">
          <thead>
            <tr>
              <SortHeader name="code" sort={table.sort} onSort={table.toggle}>Cod</SortHeader>
              <SortHeader name="name" sort={table.sort} onSort={table.toggle}>Denumire</SortHeader>
              <SortHeader name="stock" sort={table.sort} onSort={table.toggle} className="num">Stoc</SortHeader>
              {showsCost && <SortHeader name="avg_cost" sort={table.sort} onSort={table.toggle} className="num">Cost mediu</SortHeader>}
              {showsCost && <SortHeader name="last_in_price" sort={table.sort} onSort={table.toggle} className="num">Ultima intrare</SortHeader>}
              {showsCost && <SortHeader name="markup_value" sort={table.sort} onSort={table.toggle} className="num">Adaos</SortHeader>}
              {/* Sortarea pune intai produsele cele mai ieftine sau cele mai scumpe fata de piata. */}
              <SortHeader name="market_gap" sort={table.sort} onSort={table.toggle} className="num">Concurenți</SortHeader>
              {grids.map((g) => (g.is_default ? (
                <SortHeader key={g.id} name="sale_price" sort={table.sort} onSort={table.toggle} className="num">{g.name}</SortHeader>
              ) : (
                <th key={g.id} className="num">
                  {g.name}
                  {!g.is_default && (
                    <label className="discount">reducere
                      <input aria-label={`Reducere ${g.name}`} type="number" min="0" max="100" step="0.5" defaultValue={Number(g.discount)} onBlur={(e) => Number(e.target.value) !== Number(g.discount) && saveDiscount(g, e.target.value, e.target)} />%
                    </label>
                  )}
                </th>
              )))}
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.id} {...list.row(p)}>
                <td><Mark text={p.code} find={find} /></td>
                <td className="name" title={p.name}><Mark text={p.name} find={find} />{p.price_code && <span className="tag" title={`Prețurile acestui produs sunt scrise în ${p.price_code}`}>{p.price_code}{p.price_lei > 0 && ` · ≈ ${money(p.price_lei)} lei`}</span>}</td>
                <td className="num">{Number(p.stock ?? 0).toLocaleString("ro-MD")}</td>
                {showsCost && (
                  <td className="num" title={p.cost_min != null && p.cost_min !== p.cost_max ? `Seriile din stoc costă între ${money(p.cost_min)} și ${money(p.cost_max)}` : undefined}>
                    {p.avg_cost == null ? "—" : money(p.avg_cost)}
                    {p.cost_min != null && p.cost_min !== p.cost_max && <small className="cost-range">{money(p.cost_min)}–{money(p.cost_max)}</small>}
                  </td>
                )}
                {showsCost && <td className="num muted">{p.last_in_price == null ? "—" : money(p.last_in_price)}</td>}
                {showsCost && <td className={`num ${p.markup_value != null && p.markup_value < 0 ? "minus" : "muted"}`}>{p.markup_value == null ? "—" : `${p.markup_value}%`}</td>}
                {(() => {
                  const found = marketOf(p);
                  const gap = p.market_gap;
                  const old = found?.seen && Date.now() - new Date(found.seen).getTime() > 3 * 86400000;
                  return (
                    <td className="num market-cell">
                      <button
                        type="button" className={`link${old ? " muted" : ""}`} onClick={(e) => { e.stopPropagation(); setWatching(p); }}
                        title={found?.min ? `${siteTitle(found.site)}${found.in_stock ? "" : ", fără stoc"} · ${found.count} oferte · citit ${when(found.seen)}${found.doubt ? ` · ${found.doubt} de confirmat` : ""}` : found?.doubt ? `${found.doubt} pagini de confirmat` : "Caută prețurile la concurenți"}
                      >
                        {found?.min ? money(found.min) : found?.doubt ? "de confirmat" : "caută"}
                      </button>
                      {found?.min && gap != null && <small className={gap > 0 ? "minus" : "muted"} title={siteTitle(found.site)}>{gap > 0 ? "+" : ""}{gap}%</small>}
                    </td>
                  );
                })()}
                {grids.map((g) => {
                  const own = g.is_default ? p.sale_price : fixed[g.id]?.prices?.[String(p.id)];
                  const shown = own ?? gridPrice(p, fixed[g.id] ?? { ...g, prices: {} });
                  const below = showsCost && !p.price_code && p.avg_cost != null && Number(shown) < Number(p.avg_cost);
                  return (
                    <td key={g.id} className="num">
                      <PriceCell
                        value={shown} label={`${g.name} pentru ${p.name}`} title={below ? "Sub costul mediu" : undefined}
                        className={[own == null ? "computed" : "", below ? "below-cost" : ""].join(" ")}
                        onCommit={(value) => { if (changed(value, shown, own, g.is_default)) save(p, g, value); }}
                      />
                    </td>
                  );
                })}
              </tr>
            ))}
            {!rows.length && <tr><td colSpan={7 + grids.length} className="muted">Niciun produs pentru filtrele alese.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="muted list-foot">
        {rows.length} din {matching.length} produse{onlyStock ? " cu stoc" : ""}
        {matching.length > rows.length && <> · <button type="button" className="link" onClick={() => setLimit(limit + 300)}>Arată încă 300</button></>}
        {" "}· {matching.filter((p) => marketOf(p)?.min).length} au preț la concurenți
        {market.read_at && <> · concurenți citiți {when(market.read_at)}</>}
        {" "}· gri = calculat din reducere · roșu = sub costul mediu · Enter și săgețile trec pe rândul următor
      </p>
      {list.menu}
      {managing && <PriceGrids grids={grids} onClose={() => setManaging(false)} onChanged={() => setVersion((v) => v + 1)} />}
      {history && <PriceHistory product={history} onClose={() => setHistory(null)} />}
      {watching && (
        <CompetitorDialog
          product={watching} price={inLei(watching)} editable={editsGrids && !priceCurrency(watching, currencies)} onClose={() => setWatching(null)}
          onChanged={() => setMarketVersion((v) => v + 1)}
          onSetPrice={async (value) => {
            await save(watching, grids.find((g) => g.is_default), String(value));
            setWatching((old) => (old ? { ...old, sale_price: String(value) } : old));
          }}
        />
      )}
      {bulk && (
        <BulkPrices
          products={bulk} markets={Object.fromEntries(bulk.map((p) => [p.id, marketOf(p)?.min ?? null]))} onClose={() => setBulk(null)}
          onSave={async (changes) => {
            const retail = grids.find((g) => g.is_default);
            try {
              // O singura cerere pentru toate (pe bucati de 2000): ori se salveaza toata bucata, ori nimic din ea.
              for (let start = 0; start < changes.length; start += 2000) {
                const part = changes.slice(start, start + 2000).map(([product, value]) => [product.id, value]);
                await request("/api/prices/bulk/", { method: "POST", body: { price_list: retail.id, items: part } });
                applyPrices(retail, part);
              }
              setError("");
            } catch (e) {
              setError(e.message);
            }
            setBulk(null);
            list.clear();
          }}
        />
      )}

    </section>
  );
}
