import { rankRows } from "../../lib/search.js";
/* Regulile randurilor de document, fara interfata. Pretul este cu TVA inclus, ca in TN: TVA se scoate din suma. */

const cents = (value) => Math.round((value + Number.EPSILON) * 100) / 100;

/** Sumele unui rand, in lei: total cu TVA (dupa reducere), TVA din el, valoarea fara TVA si reducerea.
 * La documentul in valuta pretul e in valuta: rate = cati lei face o unitate, iar foreign = totalul in valuta. */
export function lineSums(line, rate = 1) {
  const full = cents((Number(line.qty) || 0) * (Number(line.price) || 0));
  const percent = Math.min(100, Math.max(0, Number(line.discount) || 0));
  const foreign = percent ? cents((full * (100 - percent)) / 100) : full;
  const course = Number(rate) > 0 ? Number(rate) : 1;
  const gross = course === 1 ? foreign : cents(foreign * course);
  const vatRate = Number(line.vat_rate) || 0;
  const vat = vatRate ? cents((gross * vatRate) / (100 + vatRate)) : 0;
  return { gross, vat, net: cents(gross - vat), discount: course === 1 ? cents(full - foreign) : cents((full - foreign) * course), foreign };
}

/** Sumele tuturor randurilor si totalurile documentului. */
export function docTotals(lines, rate = 1) {
  const rows = lines.map((line) => lineSums(line, rate));
  const sum = (key) => cents(rows.reduce((all, row) => all + row[key], 0));
  return { rows, gross: sum("gross"), vat: sum("vat"), net: sum("net"), discount: sum("discount"), foreign: sum("foreign"), qty: lines.reduce((all, line) => all + (Number(line.qty) || 0), 0) };
}

/** Costul unitar cu TVA al unui produs, cat se stie inainte de inregistrare: costul mediu din stoc sau ultima intrare. */
export function unitCost(product) {
  const value = product?.avg_cost ?? product?.last_in_price;
  return value == null || value === "" ? null : Number(value);
}

/** Pretul pornind de la cost: plus un procent de profit sau plus o suma in lei. */
export function priceFromCost(cost, { percent = 0, plus = 0 } = {}) {
  if (cost == null) return null;
  return String(cents(cost * (1 + (Number(percent) || 0) / 100) + (Number(plus) || 0)));
}

/** Profitul unui rand inainte de inregistrare: vanzarea cu TVA minus costul cunoscut. */
export function lineProfit(line, product) {
  const cost = unitCost(product);
  if (cost == null) return null;
  return cents(lineSums(line).gross - cost * (Number(line.qty) || 0));
}

/** Muta randul cu o pozitie in sus (-1) sau in jos (+1). */
export function moveLine(lines, index, step) {
  const target = index + step;
  if (target < 0 || target >= lines.length) return lines;
  const next = [...lines];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

/** Cautarea din ferestrele de alegere: motorul comun (greseli, sinonime, cod pe scurt), cele mai potrivite primele. */
export function searchRows(rows, text, fields, extra) {
  return rankRows(rows, text, fields, extra);
}

/** Grupa aleasa si toate subgrupele ei, ca multime de id-uri; null = toate. */
export function groupWithChildren(groups, id) {
  if (id == null) return null;
  const found = new Set([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const group of groups) if (group.parent != null && found.has(group.parent) && !found.has(group.id)) { found.add(group.id); grew = true; }
  }
  return found;
}

/** Cosul din fereastra de produse: produsul ales inca o data creste cantitatea. */
export function addToBasket(basket, product, price = "0") {
  const at = basket.findIndex((item) => item.product === product.id);
  if (at >= 0) return basket.map((item, index) => (index === at ? { ...item, qty: String((Number(item.qty) || 0) + 1) } : item));
  return [...basket, { product: product.id, qty: "1", price: String(price ?? "0") }];
}

/** Contractul propus pe un document nou: cel de banca (cel principal intai), apoi cel principal, apoi singurul. */
export function proposedContract(contracts) {
  const bank = contracts.filter((c) => c.kind !== "cash");
  return bank.find((c) => c.is_main) ?? bank[0] ?? contracts.find((c) => c.is_main) ?? (contracts.length === 1 ? contracts[0] : null);
}

/** Cursurile zilei din nomenclator, pentru alegerea tipului de curs pe document: BNM, maib, Deghest si dilerii.
 * month = raspunsul ecranului „Cursuri valutare” pentru luna documentului; rate lipseste daca ziua nu are acel curs. */
export function rateChoices(month, date, currency) {
  const cell = month?.days?.find((day) => day.date === date)?.rates?.[currency] ?? {};
  const rows = [
    ["bnm", "BNM (oficial)", cell.bnm], ["maib_sell", "maib vinde", cell.maib_sell], ["maib_buy", "maib cumpără", cell.maib_buy],
    ["deghest_sell", "Deghest vinde", cell.deghest_sell], ["deghest_buy", "Deghest cumpără", cell.deghest_buy],
    ...(month?.dealers ?? []).filter((dealer) => !dealer.currencies || dealer.currencies.includes(currency))
      .map((dealer) => [`dealer_${dealer.partner}`, `Curs ${dealer.label}`, cell.dealers?.[dealer.partner]?.rate]),
  ];
  return rows.map(([key, label, rate]) => ({ key, label, rate: rate == null || rate === "" ? null : Number(rate) }));
}

/** Grupele cu drumul lor intreg („Componente / Plăci de bază”), in ordine alfabetica: pentru alegerea grupei unui produs. */
export function groupPaths(groups) {
  const byId = new Map(groups.map((group) => [group.id, group]));
  const path = (group, seen = new Set()) => {
    const parent = byId.get(group.parent ?? null);
    return parent && !seen.has(parent.id) ? `${path(parent, new Set([...seen, group.id]))} / ${group.name}` : group.name;
  };
  return groups.map((group) => ({ id: group.id, label: path(group) })).sort((a, b) => a.label.localeCompare(b.label, "ro"));
}

/** Latimea panoului de serii dupa tragere: nu mai ingust de 170 px si nu mai lat de 70% din fereastra. */
export function panelWidth(start, moved, total) {
  return Math.round(Math.max(170, Math.min(start + moved, total * 0.7)));
}

/** Documentul in valuta, intr-un rand: „100,00 USD · curs 18,3175 · BNM”; gol la documentele in lei. */
export function foreignNote(doc) {
  if (!doc?.currency || doc.currency === "MDL" || !Number(doc.rate)) return "";
  const amount = Number(doc.amount_currency) ? `${Number(doc.amount_currency).toLocaleString("ro-MD", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${doc.currency} · ` : `${doc.currency} · `;
  const rate = Number(doc.rate).toLocaleString("ro-MD", { minimumFractionDigits: 2, maximumFractionDigits: 4 });
  return `${amount}curs ${rate}${doc.rate_name ? ` · ${doc.rate_name}` : ""}`;
}
