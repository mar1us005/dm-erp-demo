/* Regulile ferestrelor deschise: trecerea de la una la alta, ordinea filelor, redeschiderea si ce se poate tine minte. */

/** Fereastra de dupa (step 1) sau dinaintea (step -1) celei active, in cerc. De pe pagina de start: prima sau ultima. */
export function stepKey(windows, active, step) {
  if (!windows.length) return null;
  const at = windows.findIndex((w) => w.key === active);
  if (at === -1) return windows[step > 0 ? 0 : windows.length - 1].key;
  return windows[(at + step + windows.length) % windows.length].key;
}

/** Fila trasa ajunge pe locul celei peste care a fost lasata. */
export function moveTab(windows, from, to) {
  const start = windows.findIndex((w) => w.key === from);
  const end = windows.findIndex((w) => w.key === to);
  if (start === -1 || end === -1 || start === end) return windows;
  const next = [...windows];
  const [moved] = next.splice(start, 1);
  next.splice(end, 0, moved);
  return next;
}

/** Cheile ferestrelor din dreapta filei date. */
export function toRight(windows, key) {
  const at = windows.findIndex((w) => w.key === key);
  return at === -1 ? [] : windows.slice(at + 1).map((w) => w.key);
}

/** Titlul de pe fila: documentul ramane la numarul lui, jurnalul la tipul lui; pictograma spune restul. */
export function shortTitle(window) {
  const title = window.title ?? "";
  if (window.view?.kind === "document") {
    const parts = title.split(" ");
    const number = parts.at(-1);
    return parts.length > 1 && /\d/.test(number) ? number : title;
  }
  if (window.view?.kind === "journal" && title.includes(": ")) return title.split(": ").slice(1).join(": ");
  return title;
}

const DOCUMENT_ICONS = {
  invoice: "receipt", proforma: "bill", offer: "offer", reservation: "bookmark", receipt: "inbox", transfer: "transfer", inventory: "clipboard", revaluation: "coins",
  cash_in: "cashIn", cash_out: "cashOut", client_return: "undo", vendor_return: "undo",
};
const KIND_ICONS = {
  journal: "book", directory: "package", prices: "tags", supplierCodes: "barcode", contracts: "contract", money: "wallet", lists: "list",
  bankHub: "bank", efacturaHub: "receipt", sync1c: "transfer", serviceStatus: "settings", admin: "settings", company: "building",
  exchange: "transfer", scan: "scan", print: "bill", stock: "package", serials: "barcode", profit: "coins", statement: "contract",
};

/** Pictograma filei, dupa ce arata fereastra. */
export function windowIcon(view = {}) {
  if (view.kind === "document") return DOCUMENT_ICONS[view.docType] ?? "bill";
  if (view.kind === "directory" && view.directory === "partners") return "users";
  return KIND_ICONS[view.kind] ?? "window";
}

const reopens = (window) => !window.key.startsWith("new-") && window.view?.kind !== "print";

/** Ferestrele inchise de curand, cea mai noua la urma; documentele noi nesalvate nu au ce redeschide. */
export function closedPush(closed, window, limit = 10) {
  if (!reopens(window)) return closed;
  return [...closed.filter((item) => item.key !== window.key), { key: window.key, title: window.title, view: window.view }].slice(-limit);
}

/** Ce se pune intr-un spatiu de lucru: doar ferestrele care se pot redeschide, cu cheia, titlul si vederea lor. */
export function saveable(windows) {
  return windows.filter(reopens).map(({ key, title, view }) => ({ key, title, view }));
}

/* Ferestrele cu modificari nesalvate: documentul spune, bara de file arata un punct. */
const dirty = new Set();
const listeners = new Set();

export function markDirty(key, value) {
  if (value === dirty.has(key)) return;
  if (value) dirty.add(key); else dirty.delete(key);
  listeners.forEach((listener) => listener());
}

export const dirtyKeys = () => dirty;

export function watchDirty(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
