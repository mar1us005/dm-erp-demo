/* Verificarea seriilor scrise pe un rand de document, fara interfata. */
import { parseSerials } from "../../lib/format.js";

const LATIN = /[a-z]/i;
const CYRILLIC = /[Ѐ-ӿ]/;

/** Forma unei serii: literele devin A, cifrele 9, restul ramane. „SN12-AB” -> „AA99-AA”. */
export function serialShape(number) {
  return [...number].map((ch) => (/\d/.test(ch) ? "9" : /\p{L}/u.test(ch) ? "A" : ch)).join("");
}

const list = (numbers, limit = 6) => (numbers.length > limit ? `${numbers.slice(0, limit).join(", ")} și încă ${numbers.length - limit}` : numbers.join(", "));
const pieces = (n) => (n === 1 ? "o serie" : `${n} serii`);

/** Forma cea mai des intalnita si seriile care arata altfel; fara majoritate clara nu se semnaleaza nimic. */
function oddOnes(numbers) {
  const groups = new Map();
  numbers.forEach((number) => groups.set(serialShape(number), [...(groups.get(serialShape(number)) ?? []), number]));
  const [[usual, same] = []] = [...groups.entries()].sort((a, b) => b[1].length - a[1].length);
  if (!usual || numbers.length < 3 || same.length < (numbers.length * 2) / 3) return { usual: usual ?? "", odd: [] };
  return { usual, odd: numbers.filter((number) => serialShape(number) !== usual) };
}

/**
 * Problemele seriilor unui rand. text = seriile scrise; qty = cantitatea randului; others = seriile celorlalte randuri
 * ale documentului; product = produsul (pentru cod si cod de bare); known = raspunsul serverului (serii deja avute,
 * serii de pe alte ciorne, formele de pana acum), doar la intrare.
 * Intoarce { count, state, issues: [{ level: "error" | "warn" | "info", text }] }.
 */
export function checkSerials({ text = "", qty = 0, others = [], product = null, known = null }) {
  const numbers = parseSerials(text);
  const wanted = Number(qty) || 0;
  const issues = [];
  const low = numbers.map((n) => n.toLowerCase());

  if (numbers.length > wanted) issues.push({ level: "error", text: `Sunt ${pieces(numbers.length)} pentru ${wanted} buc.: ${numbers.length - wanted} în plus.` });
  else if (numbers.length < wanted) issues.push({ level: "info", text: `Mai ${wanted - numbers.length === 1 ? "lipsește o serie" : `lipsesc ${wanted - numbers.length} serii`}.` });

  const repeated = [...new Set(numbers.filter((n, i) => low.indexOf(n.toLowerCase()) !== i))];
  if (repeated.length) issues.push({ level: "error", text: `Se repetă: ${list(repeated)}.` });

  const elsewhere = new Set(others.map((n) => n.toLowerCase()));
  const shared = [...new Set(numbers.filter((n) => elsewhere.has(n.toLowerCase())))];
  if (shared.length) issues.push({ level: "error", text: `Sunt și pe alt rând al documentului: ${list(shared)}.` });

  const codes = [product?.code, product?.barcode].filter(Boolean).map((c) => String(c).toLowerCase());
  const asCode = numbers.filter((n) => codes.includes(n.toLowerCase()));
  if (asCode.length) issues.push({ level: "error", text: `${list(asCode)} este codul produsului, nu o serie.` });

  const mixed = numbers.filter((n) => LATIN.test(n) && CYRILLIC.test(n));
  if (mixed.length) issues.push({ level: "warn", text: `Litere chirilice amestecate cu latine: ${list(mixed)}.` });

  const short = numbers.filter((n) => n.length < 4);
  if (short.length) issues.push({ level: "warn", text: `Prea scurte pentru o serie: ${list(short)}.` });

  const { usual, odd } = oddOnes(numbers);
  if (odd.length) issues.push({ level: "warn", text: `Arată altfel decât restul: ${list(odd)}.` });

  if (known) {
    const own = known.existing.filter((row) => row.same_product).map((row) => row.number);
    const foreign = known.existing.filter((row) => !row.same_product);
    if (own.length) issues.push({ level: "error", text: `Au mai fost în evidență la acest produs: ${list(own)}.` });
    if (foreign.length) issues.push({ level: "warn", text: `Există deja la alt produs: ${list(foreign.map((row) => `${row.number} (${row.product_name})`), 3)}.` });
    if (known.pending.length) issues.push({ level: "warn", text: `Sunt deja pe altă ciornă: ${list(known.pending.map((row) => row.number))}.` });
    const before = known.shapes.map((row) => row.shape);
    const now = usual || (numbers[0] ? serialShape(numbers[0]) : "");
    if (before.length && now && !before.includes(now) && !odd.length) {
      issues.push({ level: "warn", text: `Până acum seriile acestui produs arătau ca „${before[0]}”; cele de acum arată ca „${now}”.` });
    }
  }
  const state = issues.some((i) => i.level === "error") ? "error" : numbers.length === wanted && wanted > 0 ? (issues.some((i) => i.level === "warn") ? "warn" : "ok") : "open";
  return { count: numbers.length, state, issues };
}

/** Starea seriilor pe fiecare rand, pentru coloana „Serii” din tabel: doar numaratoarea si repetarile, fara server. */
export function serialStates(lines, tracks) {
  return lines.map((line, index) => {
    if (!tracks(line)) return null;
    const others = lines.flatMap((other, at) => (at === index ? [] : parseSerials(other.serials ?? "")));
    const { count, state } = checkSerials({ text: line.serials ?? "", qty: line.qty, others });
    return { count, wanted: Number(line.qty) || 0, state };
  });
}

/** Seriile stau mereu cate una pe rand: spatiile, virgulele si punct-virgulele dintre ele devin rand nou
 * (asa vin dintr-un Excel sau dintr-un mesaj lipit). Randul nou de la sfarsit ramane, ca sa se poata scrie mai departe. */
export function serialLines(text) {
  return text.replace(/[^\S\n]+|[,;]+/g, "\n").replace(/\n{2,}/g, "\n").replace(/^\n/, "");
}
