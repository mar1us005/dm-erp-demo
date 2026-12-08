/* Randurile unui document: lipirea din Excel, cautarea si alegerea mai multor randuri. Fara interfata. */

const number = (value) => String(value ?? "").replace(/\s/g, "").replace(",", ".");
const isNumber = (value) => value !== "" && Number.isFinite(Number(value));

/** Randurile copiate din Excel: cod, cantitate, pret, despartite de Tab sau punct si virgula. Antetul se sare. */
export function parsePasted(text) {
  return String(text ?? "").split(/\r?\n/).map((line) => line.split(/\t|;/).map((cell) => cell.trim())).filter((cells) => cells[0]).flatMap((cells) => {
    const qty = number(cells[1]);
    const price = number(cells[2]);
    if (cells.length > 1 && cells[1] !== "" && !isNumber(qty)) return [];
    return [{ code: cells[0], qty: isNumber(qty) ? qty : "1", price: isNumber(price) ? price : "" }];
  });
}

/** Produsele randurilor lipite, dupa cod sau cod de bare; produsele inactive si codurile necunoscute raman pe dinafara. */
export function matchPasted(rows, products) {
  const known = new Map();
  for (const product of products) {
    if (product.disabled) continue;
    for (const key of [product.code, product.barcode]) if (key) known.set(String(key).toLowerCase(), product.id);
  }
  const found = [];
  const missing = [];
  for (const row of rows) {
    const product = known.get(row.code.toLowerCase());
    if (product) found.push({ product, qty: row.qty, price: row.price });
    else missing.push(row.code);
  }
  return { found, missing };
}

/** Urmatorul rand dupa `from` care contine textul in cod, denumire sau nota; de la capat daca s-a terminat. -1 = nimic. */
export function findLine(lines, productOf, text, from) {
  const needle = String(text ?? "").trim().toLowerCase();
  if (!needle || !lines.length) return -1;
  for (let step = 1; step <= lines.length; step += 1) {
    const index = (from + step + lines.length) % lines.length;
    const product = productOf(lines[index].product);
    if (`${product?.code ?? ""} ${product?.name ?? ""} ${lines[index].note ?? ""}`.toLowerCase().includes(needle)) return index;
  }
  return -1;
}

export const removeLines = (lines, chosen) => lines.filter((_, index) => !chosen.has(index));

/** Alegerea randurilor cu mouse-ul: simplu = doar el, Ctrl = adauga sau scoate, Shift = de la ancora pana la el. */
export function pickLines(chosen, anchor, index, { ctrl, shift }) {
  if (shift) {
    const [from, to] = [anchor, index].sort((a, b) => a - b);
    return new Set(Array.from({ length: to - from + 1 }, (_, i) => from + i));
  }
  if (ctrl) {
    const next = new Set(chosen);
    if (next.has(index)) next.delete(index); else next.add(index);
    return next;
  }
  return new Set([index]);
}
