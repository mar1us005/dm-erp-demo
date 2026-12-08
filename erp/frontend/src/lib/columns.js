import { useSyncExternalStore } from "react";

/* Coloanele proprii ale utilizatorului, calculate cu o formula din valorile randului si din cursul valutar.
   Se aleg in Fisier → Setari afisare → Coloane si se tin pe utilizator, cu restul setarilor de afisare.
   Formula se citeste si se calculeaza aici, pas cu pas; nu se ruleaza niciodata ca program. */

/* Ce se poate folosi intr-o formula, pe fiecare lista: numele din formula, cum il vede omul (label), campul din rand,
   ce comutator al listei trebuie pornit ca valoarea sa fie incarcata (needs) si daca e un cost (costly: cere dreptul de a-l vedea). */
export const VARIABLES = {
  products: [
    { name: "stoc", label: "Stoc", field: "stock", title: "Stocul din DM", needs: "stock" },
    { name: "rezervat", label: "Rezervat", field: "reserved", title: "Cantitatea rezervată", needs: "stock" },
    { name: "disponibil", label: "Disponibil", field: "available", title: "Stoc minus rezervat", needs: "stock" },
    { name: "cost", label: "Cost unitar", field: "avg_cost", title: "Costul unitar mediu", needs: "cost", costly: true },
    { name: "ultima_intrare", label: "Preț ultima intrare", field: "last_in_price", title: "Prețul ultimei intrări", needs: "cost", costly: true },
    { name: "pret", label: "Preț vânzare", field: "sale_price", title: "Prețul de vânzare" },
    { name: "tva", label: "TVA %", field: "vat_rate", title: "Cota TVA, în procente" },
    { name: "stoc_minim", label: "Stoc minim", field: "min_stock", title: "Stocul minim" },
    { name: "garantie", label: "Garanție (luni)", field: "warranty_months", title: "Garanția, în luni" },
    { name: "cant_1c", label: "Cantitate 1C", field: "onec_qty", title: "Cantitatea din 1C", needs: "onec" },
    { name: "cost_1c", label: "Cost 1C cu TVA", field: "onec_cost_vat", title: "Costul unitar din 1C, cu TVA", needs: "onec", costly: true },
  ],
  partners: [
    { name: "sold", label: "Sold", field: "balance", title: "Soldul din DM" },
    { name: "limita", label: "Limită credit", field: "credit_limit", title: "Limita de credit" },
    { name: "sold_1c", label: "Sold 1C", field: "onec_balance", title: "Soldul din 1C", needs: "onec" },
  ],
  // Randurile ofertei si ale contului de plata (valorile pe un rand, in lei).
  quotes: [
    { name: "cantitate", label: "Cantitate", field: "qty", title: "Cantitatea de pe rând" },
    { name: "pret", label: "Preț", field: "list_price", title: "Prețul de listă al unei unități" },
    { name: "pret_special", label: "Preț special", field: "price", title: "Prețul special al unei unități" },
    { name: "suma", label: "Suma", field: "sum", title: "Suma rândului, cu TVA" },
    { name: "piata", label: "Piața", field: "market", title: "Cel mai mic preț la concurenți" },
    { name: "stoc", label: "Stoc", field: "stock", title: "Stocul total din DM", needs: "stock" },
    { name: "cost", label: "Cost unitar", field: "cost", title: "Costul unitar mediu, cu TVA", needs: "cost", costly: true },
    { name: "castig", label: "Câștig", field: "profit", title: "Suma minus costul rândului", needs: "cost", costly: true },
    { name: "cant_1c", label: "Cantitate 1C", field: "onec_qty", title: "Cantitatea din 1C", needs: "onec" },
  ],
};
export const RATES = [
  // Cursul implicit e cel al bancii firmei (maib vinde: cat te costa valuta); fara el, cel BNM.
  { name: "curs_usd", label: "Curs USD", code: "USD", title: "Cursul dolarului la maib (vinde); BNM când lipsește" },
  { name: "curs_eur", label: "Curs EUR", code: "EUR", title: "Cursul euro la maib (vinde); BNM când lipsește" },
  { name: "curs_usd_cumpara", label: "Curs USD cumpără", code: "USD_BUY", title: "Cursul la care maib îți cumpără dolarul" },
  { name: "curs_eur_cumpara", label: "Curs EUR cumpără", code: "EUR_BUY", title: "Cursul la care maib îți cumpără euro" },
  { name: "curs_usd_bnm", label: "Curs USD BNM", code: "USD_BNM", title: "Cursul oficial BNM al dolarului" },
  { name: "curs_eur_bnm", label: "Curs EUR BNM", code: "EUR_BNM", title: "Cursul oficial BNM al euro" },
];
export const LISTS = [["products", "Produse"], ["partners", "Parteneri"], ["quotes", "Oferte și conturi"]];
/* Cand se vede coloana: intotdeauna, sau doar cand e pornit un comutator al listei. */
export const SHOW = {
  products: [["always", "Întotdeauna"], ["stock", "Când e pornit Stoc"], ["cost", "Când e pornit Cost"], ["onec", "Când e pornit 1C"]],
  partners: [["always", "Întotdeauna"], ["stock", "Când e pornit Detalii"], ["onec", "Când e pornit 1C"]],
  quotes: [["always", "Întotdeauna"], ["stock", "Când e pornit Stoc"], ["cost", "Când e pornit Cost"], ["onec", "Când e pornit 1C"]],
};
/* Ce valori sunt incarcate la fiecare alegere: Cost porneste si Stoc. */
const LOADED = { always: [], stock: ["stock"], cost: ["stock", "cost"], onec: ["onec"] };
const SWITCH = { stock: "Stoc", cost: "Cost", onec: "1C" };
export const ROUNDING = [[0, "fără zecimale"], [2, "2 zecimale"], [4, "4 zecimale"]];
/* Modele gata facute: un clic le pune in lista, cu regula „cand se vede” aleasa dupa formula. */
export const TEMPLATES = {
  products: [
    { title: "Cost în dolari", formula: "cost / curs_usd", digits: 2 },
    { title: "Cost în euro", formula: "cost / curs_eur", digits: 2 },
    { title: "Valoarea stocului", formula: "stoc * cost", digits: 2 },
    { title: "Adaos față de cost %", formula: "(pret - cost) / cost * 100", digits: 0 },
  ],
  partners: [
    { title: "Limită rămasă", formula: "limita - sold", digits: 2 },
  ],
  quotes: [
    { title: "Câștig în dolari", formula: "castig / curs_usd", digits: 2 },
    { title: "Preț special în euro", formula: "pret_special / curs_eur", digits: 2 },
    { title: "Față de piață %", formula: "(pret_special - piata) / piata * 100", digits: 0 },
  ],
};
const MAX_COLUMNS = 20;
const ALLOWED = /^[a-z0-9_ +\-*/().,]*$/i;

/* Cursurile dilerilor (curs_alfa_usd): dilerii se aleg in Cursuri valutare, deci lista lor vine de la server.
   O formula care foloseste un astfel de nume ramane valabila si inainte ca lista sa fie incarcata. */
const DEALER_RATE = /^curs_([a-z0-9]+)_(usd|eur)$/;
let dealerRates = [];

function dealerVariable(name, label) {
  const [, dealer, currency] = name.match(DEALER_RATE);
  const shown = label ?? dealer.charAt(0).toUpperCase() + dealer.slice(1);
  return {
    name, label: `Curs ${shown} ${currency.toUpperCase()}`, code: `${currency.toUpperCase()}_${dealer.toUpperCase()}`,
    title: `Ultimul curs al dilerului ${shown} din raportul lui`,
  };
}

/** Dilerii care au deja un curs, asa cum ii da /api/rates/ ({name, label}). */
export function setDealerRates(dealers) {
  dealerRates = (dealers ?? []).filter((d) => DEALER_RATE.test(d.name)).map((d) => dealerVariable(d.name, d.label));
}

export function variablesFor(list, formula = "") {
  const fixed = [...(VARIABLES[list] ?? []), ...RATES, ...dealerRates];
  const names = new Set(fixed.map((v) => v.name));
  const mentioned = [...new Set(tokens(String(formula ?? "")).map((token) => token.toLowerCase()))]
    .filter((token) => DEALER_RATE.test(token) && !names.has(token));
  return [...fixed, ...mentioned.map((name) => dealerVariable(name))];
}

function tokens(text) {
  const found = [];
  const pattern = /\s*(\d+(?:[.,]\d+)?|[a-z_][a-z0-9_]*|[-+*/()]|\S)/gi;
  for (let match = pattern.exec(text); match; match = pattern.exec(text)) found.push(match[1]);
  return found;
}

/**
 * Citeste formula. Intoarce { value(valori), uses } sau { error } cu ce e gresit, pe intelesul omului.
 * value intoarce null cand lipseste o valoare sau se imparte la zero: celula ramane goala.
 */
export function compile(text, names) {
  const source = String(text ?? "").trim();
  if (!source) return { error: "Scrie formula, de exemplu: cost / curs_usd" };
  const list = tokens(source);
  const known = new Set(names);
  const uses = [];
  let at = 0;
  const fail = (message) => { throw new Error(message); };

  const factor = () => {
    const token = list[at];
    if (token === undefined) fail("Formula e neterminată.");
    at += 1;
    if (token === "-") { const inner = factor(); return (v) => { const x = inner(v); return x == null ? null : -x; }; }
    if (token === "+") return factor();
    if (token === "(") {
      const inner = sum();
      if (list[at] !== ")") fail("Lipsește o paranteză închisă.");
      at += 1;
      return inner;
    }
    if (/^\d/.test(token)) { const number = Number(token.replace(",", ".")); return () => number; }
    if (/^[a-z_]/i.test(token)) {
      const name = token.toLowerCase();
      if (!known.has(name)) fail(`Nu cunosc „${token}”. Alege din valorile de mai jos.`);
      if (!uses.includes(name)) uses.push(name);
      return (v) => {
        const raw = v[name];
        if (raw == null || raw === "") return null;
        const number = Number(raw);
        return Number.isFinite(number) ? number : null;
      };
    }
    if (token === ")") return fail("E o paranteză închisă în plus.");
    if ("*/".includes(token)) return fail("Formula e neterminată.");
    return fail(`Nu pot folosi „${token}” într-o formulă.`);
  };
  const product = () => {
    let left = factor();
    while (list[at] === "*" || list[at] === "/") {
      const divide = list[at] === "/";
      at += 1;
      const [a, b] = [left, factor()];
      left = (v) => {
        const [x, y] = [a(v), b(v)];
        if (x == null || y == null || (divide && y === 0)) return null;
        return divide ? x / y : x * y;
      };
    }
    return left;
  };
  function sum() {
    let left = product();
    while (list[at] === "+" || list[at] === "-") {
      const minus = list[at] === "-";
      at += 1;
      const [a, b] = [left, product()];
      left = (v) => {
        const [x, y] = [a(v), b(v)];
        if (x == null || y == null) return null;
        return minus ? x - y : x + y;
      };
    }
    return left;
  }

  try {
    const value = sum();
    if (at < list.length) {
      const token = list[at];
      if (token === ")") fail("E o paranteză închisă în plus.");
      if (/^[a-z_\d(]/i.test(token)) fail(`Lipsește o operație (+ − × ÷) înainte de „${token}”.`);
      fail(`Nu pot folosi „${token}” într-o formulă.`);
    }
    return { value, uses };
  } catch (error) {
    return { error: error.message };
  }
}

/** Doar coloanele bine formate; o lista sau o regula necunoscuta revine la cea implicita sau cade. */
export function cleanColumns(columns) {
  const seen = new Set();
  return (Array.isArray(columns) ? columns : []).flatMap((column) => {
    if (!column || typeof column !== "object") return [];
    const id = String(column.id ?? "").slice(0, 20);
    const list = String(column.list ?? "");
    const title = String(column.title ?? "").trim().slice(0, 40);
    const formula = String(column.formula ?? "").trim().slice(0, 200);
    if (!id || seen.has(id) || !VARIABLES[list] || !title || !formula || !ALLOWED.test(formula)) return [];
    seen.add(id);
    const show = SHOW[list].some(([code]) => code === column.show) ? column.show : "always";
    const digits = ROUNDING.some(([value]) => value === Number(column.digits)) ? Number(column.digits) : 2;
    return [{ id, list, title, formula, show, digits }];
  }).slice(0, MAX_COLUMNS);
}

export function newColumn(list, existing, template = null) {
  let id = "";
  do { id = `c${Math.random().toString(36).slice(2, 8)}`; } while (existing.some((column) => column.id === id));
  if (!template) return { id, list, title: "", formula: "", show: "always", digits: 2 };
  return { id, list, title: template.title, formula: template.formula, show: suggestShow(template.formula, list), digits: template.digits };
}

/** Formula asa cum o citeste omul: numele valorilor in loc de cele scurte si semnele obisnuite ale operatiilor. */
export function readable(formula, list) {
  const labels = new Map(variablesFor(list, formula).map((v) => [v.name, v.label]));
  const signs = { "*": "×", "/": "÷", "-": "−" };
  return tokens(String(formula ?? "")).reduce((text, token, index, all) => {
    const word = labels.get(token.toLowerCase()) ?? signs[token] ?? token.replace(".", ",");
    const glued = index === 0 || all[index - 1] === "(" || token === ")";
    return `${text}${glued ? "" : " "}${word}`;
  }, "");
}

/* Ce comutatoare ale listei trebuie pornite ca toate valorile formulei sa fie incarcate. */
function needsOf(formula, list) {
  const variables = variablesFor(list, formula);
  const checked = compile(formula, variables.map((v) => v.name));
  if (checked.error) return [];
  return [...new Set(checked.uses.map((name) => variables.find((v) => v.name === name)?.needs).filter(Boolean))];
}

/** Propunerea pentru „cand se vede”: comutatorul care incarca valorile folosite; fara nevoi, intotdeauna. */
export function suggestShow(formula, list) {
  const needs = needsOf(formula, list);
  if (needs.includes("cost")) return "cost";
  if (needs.includes("stock")) return "stock";
  if (needs.includes("onec")) return "onec";
  return "always";
}

/** De ce ar ramane coloana goala cu alegerea facuta; text gol cand totul e in regula. */
export function showProblem(column) {
  const loaded = LOADED[column.show] ?? [];
  const missing = needsOf(column.formula, column.list).filter((need) => !loaded.includes(need));
  if (!missing.length) return "";
  const switches = missing.map((need) => `butonul ${SWITCH[need]}`).join(" și ");
  return `Formula folosește valori care se încarcă doar cu ${switches} pornit. Fără el coloana rămâne goală.`;
}

/** Un exemplu calculat pe primul rand care are toate valorile: numele randului, valorile folosite si rezultatul. */
export function example(column, rows, rates) {
  const variables = variablesFor(column.list, column.formula);
  const checked = compile(column.formula, variables.map((v) => v.name));
  if (checked.error) return null;
  const used = checked.uses.map((name) => variables.find((v) => v.name === name));
  const values = (row) => Object.fromEntries(used.map((v) => [v.name, v.code ? rates?.[v.code] : row[v.field]]));
  for (const row of rows) {
    const result = checked.value(values(row));
    if (result == null) continue;
    return {
      name: row.name,
      parts: used.map((v) => `${v.label} ${formatValue(Number(values(row)[v.name]), 2)}`),
      result: formatValue(result, column.digits ?? 2),
    };
  }
  return null;
}

/** Muta coloana cu un loc mai sus (-1) sau mai jos (+1) printre coloanele aceleiasi liste; ordinea e cea din lista. */
export function moveColumn(columns, id, step) {
  const at = columns.findIndex((column) => column.id === id);
  if (at === -1) return columns;
  let other = at + step;
  while (other >= 0 && other < columns.length && columns[other].list !== columns[at].list) other += step;
  if (other < 0 || other >= columns.length) return columns;
  const next = [...columns];
  [next[at], next[other]] = [next[other], next[at]];
  return next;
}

export function formatValue(value, digits) {
  if (value == null) return "—";
  return value.toLocaleString("ro-MD", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/**
 * Coloanele proprii ale unei liste, gata de pus langa cele obisnuite. Valoarea se calculeaza o data pe rand
 * (value) si se tine in rand sub cheia coloanei, ca sortarea si exportul sa mearga la fel ca la celelalte.
 */
export function columnsFor(columns, list, { withCost, rates }) {
  return cleanColumns(columns).filter((column) => column.list === list).flatMap((column) => {
    const variables = variablesFor(list, column.formula);
    const byName = new Map(variables.map((v) => [v.name, v]));
    const formula = compile(column.formula, variables.map((v) => v.name));
    if (formula.error) return [];
    const used = formula.uses.map((name) => byName.get(name));
    if (!withCost && used.some((v) => v.costly)) return [];
    const key = `x_${column.id}`;
    const value = (row) => formula.value(Object.fromEntries(used.map((v) => [v.name, v.code ? rates?.[v.code] : row[v.field]])));
    return [{
      key, title: column.title, num: true, width: "150px", when: column.show === "always" ? undefined : column.show,
      value, usesRates: used.some((v) => v.code), render: (row) => formatValue(row[key], column.digits), text: (row) => row[key],
    }];
  });
}

/* Coloanele utilizatorului curent: le pune setarile de afisare, le citesc listele. */
let current = [];
const listeners = new Set();

export function setColumns(columns) {
  const next = cleanColumns(columns);
  if (JSON.stringify(next) === JSON.stringify(current)) return;
  current = next;
  listeners.forEach((listener) => listener());
}

export function useColumns() {
  return useSyncExternalStore((listener) => { listeners.add(listener); return () => listeners.delete(listener); }, () => current);
}
