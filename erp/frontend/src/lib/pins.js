/* Alegerile omului pe acest calculator: comenzile puse in bara rapida, ferestrele deschise la pornire
   si notificarile ascunse pana maine. */
function read(key, fallback, store) {
  try {
    const value = JSON.parse(store.getItem(key) ?? "null");
    return value ?? fallback;
  } catch {
    return fallback;
  }
}

function write(key, value, store) {
  try { store.setItem(key, JSON.stringify(value)); } catch { /* fara memorie locala alegerea tine doar pana la reincarcare */ }
  return value;
}

const LIMIT = 8;

export function pinnedCommands(user, store = localStorage) {
  const rows = read(`erp-pinned-commands-${user}`, [], store);
  return Array.isArray(rows) ? rows.filter((title) => typeof title === "string") : [];
}

/** Pune comanda in bara rapida sau o scoate. Cel mult opt, ca bara sa ramana citibila. */
export function toggleCommand(user, title, store = localStorage) {
  const rows = pinnedCommands(user, store);
  const next = rows.includes(title) ? rows.filter((row) => row !== title) : [...rows, title].slice(-LIMIT);
  return write(`erp-pinned-commands-${user}`, next, store);
}

export function pinnedWindows(user, store = localStorage) {
  const rows = read(`erp-pinned-windows-${user}`, [], store);
  return Array.isArray(rows) ? rows.filter((row) => row && row.key && row.view?.kind) : [];
}

/** Fereastra se deschide singura la pornire, sau nu mai. Documentele noi, nesalvate, nu se pot fixa. */
export function toggleWindow(user, window, store = localStorage) {
  const rows = pinnedWindows(user, store);
  if (rows.some((row) => row.key === window.key)) return write(`erp-pinned-windows-${user}`, rows.filter((row) => row.key !== window.key), store);
  if (window.key.startsWith("new-")) return rows;
  return write(`erp-pinned-windows-${user}`, [...rows, { key: window.key, title: window.title, view: window.view }].slice(-LIMIT), store);
}

export const noticeId = (notice) => `${notice.kind}-${notice.doc ?? ""}`;

/** Ascunde notificarea pana maine: daca lucrul ramane nefacut, apare din nou. */
export function hideNotice(user, notice, day, store = localStorage) {
  const hidden = read(`erp-hidden-notices-${user}`, {}, store);
  return write(`erp-hidden-notices-${user}`, { ...Object.fromEntries(Object.entries(hidden).filter(([, value]) => value === day)), [noticeId(notice)]: day }, store);
}

export function visibleNotices(user, notices, day, store = localStorage) {
  const hidden = read(`erp-hidden-notices-${user}`, {}, store);
  return notices.filter((notice) => hidden[noticeId(notice)] !== day);
}

/** Alegerile de pe cont, scrise si pe acest calculator. */
export function storeDesk(user, desk, store = localStorage) {
  write(`erp-pinned-commands-${user}`, desk.commands ?? [], store);
  write(`erp-pinned-windows-${user}`, desk.windows ?? [], store);
  write(`erp-recent-${user}`, desk.recent ?? [], store);
}

/** Contul nu are inca nimic tinut minte? Atunci alegerile de pe acest calculator urca pe cont. */
export const emptyDesk = (desk) => !desk || !(desk.commands?.length || desk.windows?.length || desk.recent?.length);
