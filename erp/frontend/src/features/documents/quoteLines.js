/* Randurile ofertei si ale contului de plata: Pret (de lista), Red. % si Pret special. Pretul randului (price) este
   pretul special, din care se face suma; list_price e pretul de lista, iar reducerea se socoteste dintre ele. */

const cents = (value) => Math.round(value * 100) / 100;

/** Pretul special dupa reducere, in bani intregi. */
export function specialFrom(list, percent) {
  const base = Number(list) || 0;
  const cut = Math.min(100, Math.max(0, Number(percent) || 0));
  return String(cents(base * (1 - cut / 100)));
}

/** Reducerea in procente dintre pretul de lista si cel special; gol cand nu este. */
export function percentOf(list, price) {
  const base = Number(list) || 0;
  if (!base || !(Number(price) < base)) return "";
  return String(cents((1 - Number(price) / base) * 100));
}

/** Randul citit de pe server: oferta veche cu reducere pe rand trece pe pretul special, ca suma sa ramana aceeasi. */
export function quoteLine(line) {
  const percent = Number(line.discount) || 0;
  if (line.list_price !== "" && line.list_price != null) return line;
  if (!percent) return { ...line, list_price: line.price };
  return { ...line, list_price: line.price, price: specialFrom(line.price, percent), discount: "" };
}

/** Pretul propus din piata, in valuta documentului (rate = cati lei face o unitate). */
export function marketPrice(found, rate = 1) {
  if (!found?.price) return null;
  return Number(rate) > 0 && Number(rate) !== 1 ? String(cents(Number(found.price) / Number(rate))) : String(Number(found.price));
}

/** Randurile noi (fara pret de lista) primesc pretul din piata; fara piata raman la pretul din fisa sau din grila. */
export function fillMarket(lines, prices, rate = 1) {
  return lines.map((line) => {
    if (!line.product || (line.list_price !== "" && line.list_price != null)) return line;
    const price = marketPrice(prices[String(line.product)], rate);
    return price ? { ...line, list_price: price, price, pct: undefined } : { ...line, list_price: line.price };
  });
}

/** „Recalculeaza din piata”: pretul de lista se ia din nou din piata, iar reducerea fiecarui rand ramane aceeasi. */
export function refreshMarket(lines, prices, rate = 1) {
  let changed = 0;
  const next = lines.map((line) => {
    const price = marketPrice(prices[String(line.product)], rate);
    if (!price) return line;
    const percent = line.pct ?? percentOf(line.list_price, line.price);
    const special = specialFrom(price, percent);
    if (Number(price) === Number(line.list_price) && Number(special) === Number(line.price)) return line;
    changed += 1;
    return { ...line, list_price: price, price: special };
  });
  return { lines: next, changed };
}

/** Eticheta de sub pret: de unde vine pretul de lista. */
export function priceSource(line, found, rate = 1) {
  const price = marketPrice(found, rate);
  if (!price || Number(price) !== Number(line.list_price)) return null;
  // Fara dreptul de a vedea costuri serverul nu spune daca pretul a stat la adaosul minim.
  if (!found.source) return { text: "propus din piață" };
  return found.source === "floor"
    ? { text: "adaos minim", floor: true }
    : { text: `piață: ${found.site_title}` };
}

/**
 * Valorile unui rand, pentru coloanele Stoc, Cost si cele proprii si pentru sortare. extra = ce s-a adus despre
 * produs (stoc, cost, 1C); here = depozitul ofertei. Costul si castigul sunt in lei, cu TVA.
 */
export function quoteRow(line, product, { sum, found, extra, here, rate = 1 } = {}) {
  const qty = Number(line.qty) || 0;
  const cost = extra?.avg_cost == null || extra?.avg_cost === "" ? null : Number(extra.avg_cost);
  const value = Number(sum) || 0;
  const profit = cost == null ? null : cents(value - cost * qty);
  const place = (extra?.stock_by_warehouse ?? []).find((item) => item.warehouse === here);
  return {
    code: product?.code ?? "", name: product?.name ?? line.product_name ?? "", qty,
    list_price: Number(line.list_price) || 0, price: Number(line.price) || 0, sum: value,
    pct: Number(line.pct ?? percentOf(line.list_price, line.price)) || 0,
    market: found?.market == null ? null : Number(found.market) / (Number(rate) || 1),
    stock: extra?.stock == null ? null : Number(extra.stock), here: place ? Number(place.qty) : extra ? 0 : null,
    onec_qty: extra?.onec_qty == null ? null : Number(extra.onec_qty),
    // Adaosul, ca in Preturi: castigul fata de cost.
    cost, profit, margin: profit == null || !cost || !qty ? null : cents((profit / (cost * qty)) * 100),
  };
}

/** Randurile ordonate dupa o coloana (asc sau desc); golurile la sfarsit, textul in ordinea alfabetului romanesc. */
export function sortLines(lines, rows, key, dir = "asc") {
  const sign = dir === "desc" ? -1 : 1;
  return lines
    .map((line, index) => ({ line, row: rows[index], index }))
    .sort((a, b) => {
      const x = a.row?.[key];
      const y = b.row?.[key];
      if (x == null || x === "") return y == null || y === "" ? a.index - b.index : 1;
      if (y == null || y === "") return -1;
      const order = typeof x === "string" ? x.localeCompare(y, "ro", { numeric: true }) : x - y;
      return order * sign || a.index - b.index;
    })
    .map((item) => item.line);
}

/**
 * Ce lipseste din depozit ca oferta sa devina factura: pe produs (randurile aceluiasi produs se aduna), cat trebuie si
 * cat este in depozitul ales. Serviciile nu au stoc. stock = randurile din /api/products/?stock=1.
 */
export function missingStock(lines, stock, here) {
  const byId = new Map(stock.map((row) => [String(row.id), row]));
  const need = new Map();
  for (const line of lines) {
    const row = byId.get(String(line.product));
    if (!row || row.kind === "service") continue;
    need.set(String(line.product), (need.get(String(line.product)) ?? 0) + (Number(line.qty) || 0));
  }
  return [...need].flatMap(([id, qty]) => {
    const row = byId.get(id);
    const have = Number((row.stock_by_warehouse ?? []).find((place) => place.warehouse === here)?.qty ?? 0);
    return have < qty ? [{ name: row.name, need: qty, have }] : [];
  });
}
