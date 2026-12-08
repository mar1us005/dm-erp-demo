/* Combinatiile de taste ale aplicatiei. Fiecare utilizator le poate schimba (Fisier → Setari afisare → Taste);
   meniurile, bara de butoane si bara de jos arata mereu combinatia aleasa. */

export const KEY_ACTIONS = [
  ["products", "Produse", "alt+h"],
  ["partners", "Clienți și furnizori", "alt+k"],
  ["journal", "Jurnal general", "alt+j"],
  ["clientJournal", "Jurnal pe parteneri", "alt+l"],
  ["bankJournal", "Jurnal bancă", "alt+b"],
  ["stock", "Stare depozit", "alt+s"],
  ["serials", "Registrul seriilor", "alt+f"],
  ["invoice", "Factură nouă", "alt+n"],
  ["receipt", "Intrare nouă", "alt+o"],
  ["transfer", "Transfer nou", "alt+t"],
  ["inventory", "Inventar nou", "alt+i"],
  ["reservation", "Rezervare nouă", "ctrl+r"],
  ["cashIn", "Încasare nouă", ""],
  ["cashOut", "Plată nouă", ""],
  ["search", "Căutare rapidă", "ctrl+k"],
  ["home", "Pagina de start", ""],
  ["display", "Setări afișare", ""],
  ["lock", "Blochează ecranul", "ctrl+shift+l"],
  ["menu", "Deschide meniul (apoi săgețile)", "f10"],
  ["company", "Firma mea", ""],
  ["admin", "Administrare", ""],
  ["exchange", "Import și export", ""],
  ["nextWindow", "Fereastra următoare", "f8"],
  ["prevWindow", "Fereastra anterioară", "shift+f8"],
  ["closeWindow", "Închide fereastra", "alt+w"],
  ["reopenWindow", "Redeschide ultima fereastră închisă", "alt+shift+t"],
];
export const DEFAULT_KEYS = Object.fromEntries(KEY_ACTIONS.map(([id, , combo]) => [id, combo]));

/* Combinatii care raman ale browserului sau ale ferestrelor (lucrul cu textul, tabelele, inchiderea). */
export const RESERVED = new Set([
  "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+y", "ctrl+a", "ctrl+f", "ctrl+p", "ctrl+s", "ctrl+w", "ctrl+t", "ctrl+n",
  "ctrl+l", "ctrl+h", "ctrl+j", "ctrl+d", "alt+f4", "f1", "f2", "f3", "f5", "f6", "f9", "f11", "f12",
]);
const VALID = /^(ctrl\+)?(alt\+)?(shift\+)?([a-z0-9]|f([1-9]|1[0-2]))$/;

let current = { ...DEFAULT_KEYS };

/** Combinatia apasata, scrisa la fel ca in setari: „ctrl+alt+shift+x” sau „f8”. Doar tastele modificatoare: "". */
export function comboOf(event) {
  const key = (event.key || "").toLowerCase();
  if (["control", "alt", "shift", "meta", "altgraph", "dead"].includes(key)) return "";
  const named = /^f([1-9]|1[0-2])$/.test(key) ? key : event.code?.startsWith("Key") ? event.code.slice(3).toLowerCase() : event.code?.startsWith("Digit") ? event.code.slice(5) : key;
  return `${event.ctrlKey ? "ctrl+" : ""}${event.altKey ? "alt+" : ""}${event.shiftKey ? "shift+" : ""}${named}`;
}

/** Combinatia se poate folosi: forma corecta, nu e a browserului si cere o tasta modificatoare (sau e F4-F12). */
export function usable(combo) {
  if (!combo) return true;
  if (!VALID.test(combo) || RESERVED.has(combo)) return false;
  return combo.includes("+") || /^f(4|7|8|10)$/.test(combo);
}

/** Doar actiunile cunoscute si combinatiile permise; o combinatie folosita de doua ori ramane la prima actiune. */
export function cleanKeys(keys) {
  const source = keys && typeof keys === "object" ? keys : {};
  const used = new Set();
  return Object.fromEntries(KEY_ACTIONS.map(([id, , fallback]) => {
    let combo = typeof source[id] === "string" ? source[id] : fallback;
    if (!usable(combo) || (combo && used.has(combo))) combo = used.has(fallback) ? "" : fallback;
    if (combo) used.add(combo);
    return [id, combo];
  }));
}

export function setKeys(keys) {
  current = cleanKeys(keys);
}

/** Eticheta pentru meniuri si butoane: „Alt+H”, „Ctrl+Shift+K”, „F8”. */
export function keyLabel(idOrCombo) {
  const combo = idOrCombo in current ? current[idOrCombo] : idOrCombo;
  if (!combo) return "";
  return combo.split("+").map((part) => (part.length === 1 ? part.toUpperCase() : part[0].toUpperCase() + part.slice(1))).join("+");
}

/** Actiunea legata de combinatia apasata, sau null. */
export function actionFor(combo) {
  return Object.entries(current).find(([, value]) => value && value === combo)?.[0] ?? null;
}
