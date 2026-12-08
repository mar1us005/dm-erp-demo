/* Meniul de clic dreapta si tastele comune listelor din Nomenclatoare. */

const KEYS = { ArrowDown: "down", ArrowUp: "up", Enter: "open", Insert: "new", F9: "copy", F2: "rename", Delete: "delete", ContextMenu: "menu" };

/** Ce face o tasta intr-o lista: aceeasi in toate. */
export function keyAction(event) {
  if ((event.ctrlKey || event.metaKey) && String(event.key).toLowerCase() === "a") return "all";
  if (event.key === "F10" && event.shiftKey) return "menu";
  if (event.ctrlKey || event.altKey || event.metaKey) return null;
  return KEYS[event.key] ?? null;
}

const joined = (parts) => parts.filter((part) => part.length).flatMap((part, index) => (index ? ["-", ...part] : part));

/**
 * Meniul unui rand. Ordinea e aceeasi peste tot: Deschide, Nou, Copiaza ca nou, actiunile listei, copierea, Sterge.
 * `group` sunt randurile alese; pe mai multe randuri raman doar actiunile in bloc.
 */
export function listMenu({ row, group = [row], open, rename, create, copy, remove, canRemove = () => true, extra = [], copies = [], newLabel = "Nou" }) {
  const many = group.length > 1;
  const first = [];
  if (open && !many) first.push({ label: "Deschide", keys: "Enter", onSelect: () => open(row) });
  if (rename && !many) first.push({ label: "Redenumește", keys: "F2", onSelect: () => rename(row) });
  if (create && !many) first.push({ label: newLabel, keys: "Insert", onSelect: () => create() });
  if (copy && !many) first.push({ label: "Copiază ca nou", keys: "F9", onSelect: () => copy(row) });
  const last = [];
  if (remove) {
    const allowed = group.filter(canRemove);
    last.push({
      label: many ? `Șterge ${allowed.length || group.length} rânduri` : "Șterge", keys: "Delete", danger: true,
      disabled: !allowed.length, onSelect: () => remove(allowed),
    });
  }
  return joined([first, extra, many ? [] : copies, last]);
}

/** Meniul de pe locul gol al listei. */
export function blankMenu({ create, newLabel = "Nou", copies = [] }) {
  return joined([create ? [{ label: newLabel, keys: "Insert", onSelect: () => create() }] : [], copies]);
}

/** Textul taiat in bucati, cu cele care se potrivesc cautarii marcate. */
export function markParts(text, find) {
  const value = String(text ?? "");
  const needle = String(find ?? "").trim().toLowerCase();
  if (!value) return [];
  if (!needle) return [{ text: value, hit: false }];
  const parts = [];
  const lower = value.toLowerCase();
  let from = 0;
  for (let at = lower.indexOf(needle); at !== -1; at = lower.indexOf(needle, from)) {
    if (at > from) parts.push({ text: value.slice(from, at), hit: false });
    parts.push({ text: value.slice(at, at + needle.length), hit: true });
    from = at + needle.length;
  }
  if (from < value.length) parts.push({ text: value.slice(from), hit: false });
  return parts;
}

/** Legenda tastelor din subsolul listei: doar ce stie lista. */
export function keyHint({ open, create, copy, rename, remove }) {
  return [open && "Enter deschide", rename && "F2 redenumește", create && "Insert nou", copy && "F9 copie", remove && "Delete șterge"].filter(Boolean).join(" · ");
}

/** Mutarea unui rand peste vecinul lui: ce ordine primesc cei doi. Ordinea egala se desparte cu unu. */
export function neighbours(rows, id, step) {
  const at = rows.findIndex((row) => row.id === id);
  const other = rows[at + step];
  if (at === -1 || !other) return [];
  const mine = rows[at];
  if (mine.order === other.order) return [{ id: mine.id, order: mine.order + step }, { id: other.id, order: other.order }];
  return [{ id: mine.id, order: other.order }, { id: other.id, order: mine.order }];
}
