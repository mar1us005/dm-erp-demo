/** Meniul de clic dreapta pentru un rand din nomenclator. */
export function rowActions(row, act, { isProducts }) {
  const items = [
    { label: "Deschide", keys: "Enter", onSelect: () => act.startEdit(row) },
    { label: isProducts ? "Produs nou" : "Agent nou", keys: "Insert", onSelect: () => act.startNew() },
    { label: "Copiază ca nou", keys: "F9", onSelect: () => act.startCopy(row) },
    ...(act.card ? [{ label: isProducts ? "Fișa produsului" : "Pagina agentului", onSelect: () => act.card(row) }] : []),
    ...(act.movement ? [{ label: "Mișcarea produsului", keys: "F6", onSelect: () => act.movement(row) }] : []),
    "-",
    { label: "Mută în grupa…", onSelect: () => act.move(row) },
    ...(act.bulk ? [{ label: "Modifică în bloc…", onSelect: () => act.bulk(row) }] : []),
    { label: isProducts ? "Copiază codul" : "Copiază codul fiscal", onSelect: () => act.copyCode(row) },
    "-",
  ];
  if (row.disabled) {
    items.push({ label: "Reactivează", onSelect: () => act.setInactive(row, false) });
  } else if (row.in_1c) {
    items.push({ label: "Marchează ca inactiv", keys: "Delete", onSelect: () => act.askRemove(row) });
  } else {
    items.push({ label: "Șterge", keys: "Delete", danger: true, onSelect: () => act.askRemove(row) });
  }
  return items;
}

/** Randul urmator sau anterior la sageti; fara selectie porneste de la primul. */
export function nextRow(rows, currentId, step) {
  if (rows.length === 0) return null;
  const at = rows.findIndex((row) => row.id === currentId);
  if (at === -1) return rows[0].id;
  return rows[Math.min(rows.length - 1, Math.max(0, at + step))].id;
}

/** Grupele in ordinea arborelui, cu adancimea pentru indentare. */
export function groupOptions(groups) {
  const result = [];
  const walk = (parent, depth) => {
    groups.filter((g) => (g.parent ?? null) === parent).forEach((g) => {
      result.push({ ...g, depth });
      walk(g.id, depth + 1);
    });
  };
  walk(null, 0);
  return result;
}

/** In documente se aleg doar cele active; cel deja ales ramane vizibil. */
export function selectable(rows, chosen) {
  return rows.filter((row) => !row.disabled || String(row.id) === String(chosen));
}

const collator = new Intl.Collator("ro", { numeric: true, sensitivity: "base" });

/** Sortare la clic pe antet. Numerele (stoc, cost) se compara ca numere, golurile la sfarsit. */
export function sortRows(rows, key, dir) {
  if (!key) return rows;
  const sign = dir === "desc" ? -1 : 1;
  return [...rows].sort((a, b) => {
    const [x, y] = [a[key], b[key]];
    if (x == null || x === "") return y == null || y === "" ? 0 : 1;
    if (y == null || y === "") return -1;
    const numeric = typeof x === "number" || (!Number.isNaN(Number(x)) && !Number.isNaN(Number(y)) && key !== "code");
    return sign * (numeric ? Number(x) - Number(y) : collator.compare(String(x), String(y)));
  });
}

/** Al doilea clic pe aceeasi coloana inverseaza ordinea. */
export function nextSort(sort, key) {
  return sort.key === key ? { key, dir: sort.dir === "asc" ? "desc" : "asc" } : { key, dir: "asc" };
}

/** Selectie ca in Explorer: clic = unul, Ctrl = adauga/scoate, Shift = interval de la ultimul ales. */
export function pickRows(rows, picked, anchor, id, { ctrl, shift }) {
  if (shift && anchor != null) {
    const ids = rows.map((r) => r.id);
    const [from, to] = [ids.indexOf(anchor), ids.indexOf(id)].sort((a, b) => a - b);
    if (from === -1) return new Set([id]);
    return new Set([...(ctrl ? picked : []), ...ids.slice(from, to + 1)]);
  }
  if (ctrl) {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  }
  return new Set([id]);
}

const has = (value) => value != null && Number(value) !== 0;

/**
 * Ce produse arata lista dupa butoanele pornite. 1C e doar o vedere: stocul real ramane in DM.
 * Stoc/Cost = cu stoc in DM; 1C = cu sold in contabilitate; ambele = oricare; diff = doar nepotrivirile.
 */
export function visibleRows(rows, { stock, onec, diff }) {
  if (!stock && !onec) return rows;
  return rows.filter((row) => {
    if (stock && onec && diff) return Number(row.stock ?? 0) !== Number(row.onec_qty ?? 0);
    return (stock && has(row.stock)) || (onec && has(row.onec_qty));
  });
}

/** Cate randuri vizibile are fiecare grupa direct (subgrupele le aduna arborele). */
export function countByGroup(rows) {
  const counts = new Map();
  rows.forEach((row) => counts.set(row.group ?? null, (counts.get(row.group ?? null) ?? 0) + 1));
  return counts;
}

/** Textul de sub lista, dupa filtru. */
export function listCaption(count, { stock, onec, diff }, many) {
  if (stock && onec) return diff ? `${count} ${many} unde DM și 1C diferă` : `${count} ${many} cu stoc în DM sau sold în 1C`;
  if (stock) return `${count} ${many} pe stoc în DM`;
  if (onec) return `${count} ${many} cu sold în 1C`;
  return `${count} ${many}`;
}

/* Totalurile de sub lista de produse: bucatile si valoarea din DM si din 1C, pentru randurile afisate. */
export function listTotals(rows, { stock, onec }, withCost) {
  const sum = (key) => rows.reduce((all, row) => all + Number(row[key] ?? 0), 0);
  const pieces = (value) => `${value.toLocaleString("ro-MD", { maximumFractionDigits: 3 })} buc`;
  const amount = (value) => `${value.toLocaleString("ro-MD", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} MDL`;
  const parts = [];
  if (stock) parts.push(`în DM ${pieces(sum("stock"))}${withCost ? `, ${amount(rows.reduce((all, r) => all + Number(r.stock ?? 0) * Number(r.avg_cost ?? 0), 0))}` : ""}`);
  if (onec) parts.push(`în 1C ${pieces(sum("onec_qty"))}${withCost ? `, ${amount(sum("onec_value"))}` : ""}`);
  return parts;
}

/* Problemele de cod fiscal, pe scurt, pentru eticheta din lista de parteneri. */
export const FISCAL_ISSUES = {
  invalid: ["cod greșit", "Codul fiscal din Moldova are 13 cifre."],
  duplicate: ["dublură", "Același cod fiscal îl are și alt partener."],
};

/* Partenerul a lucrat cu noi ca client, furnizor sau ambele, dupa documentele inregistrate. */
export function usedAs(sides) {
  if (!sides?.length) return "fără documente";
  return sides.map((side) => (side === "client" ? "Client" : "Furnizor")).join(", ");
}

/* Filtrele rapide din lista de produse. */
export const QUICK_FILTERS = [
  ["", "Toate produsele"],
  ["no_group", "Fără grupă"],
  ["idle", "Nemișcate de peste 90 de zile"],
  ["below_min", "Sub stocul minim"],
];
export const IDLE_DAYS = 90;

export function quickFilter(rows, key, today = new Date()) {
  if (key === "no_group") return rows.filter((row) => row.group == null);
  if (key === "idle") {
    const limit = new Date(today);
    limit.setDate(limit.getDate() - IDLE_DAYS);
    const edge = limit.toISOString().slice(0, 10);
    return rows.filter((row) => Number(row.stock ?? 0) > 0 && (!row.last_move || row.last_move < edge));
  }
  if (key === "below_min") return rows.filter((row) => row.min_stock != null && Number(row.available ?? row.stock ?? 0) < Number(row.min_stock));
  return rows;
}

/* Exportul listei afisate pentru Excel: separator ";" si virgula zecimala, ca in setarile romanesti. */
export function toCsv(columns, rows) {
  const cell = (value) => {
    const text = value == null ? "" : String(value);
    return /[";\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const value = (column, row) => {
    const raw = column.text ? column.text(row) : row[column.key];
    if (column.num && raw != null && raw !== "") return String(raw).replace(".", ",");
    // Un text care incepe cu = + - @ ar fi rulat de Excel ca formula; apostroful il pastreaza ca text.
    return typeof raw === "string" && /^[=+\-@\t\r]/.test(raw) ? `'${raw}` : raw;
  };
  const lines = [columns.map((c) => cell(c.title)).join(";"), ...rows.map((row) => columns.map((c) => cell(value(c, row))).join(";"))];
  return `\uFEFF${lines.join("\r\n")}`;
}

/** Coloanele care au macar o valoare in randurile vederii; o lista goala le pastreaza pe toate. */
export function withValues(columns, rows) {
  if (!rows.length) return columns;
  return columns.filter((column) => !column.blank || !rows.every(column.blank));
}

/* Starea unui produs fata de 1C: clasa punctului, cuvantul din lista, explicatia. */
export const SYNC_STATES = {
  ok: ["ok", "sincronizat", "Este la zi în 1C"],
  pending: ["sync", "de trimis", "Pleacă în 1C la următoarea trimitere"],
  conflict: ["warn", "diferență", "Diferă de 1C: alege ce rămâne, din „diferențe”"],
  error: ["danger", "eroare", "1C a refuzat trimiterea"],
  excluded: ["off", "doar DM", "Nu se trimite în 1C"],
};

export function unsynced(rows) {
  return rows.filter((row) => row.sync === "pending" || row.sync === "error" || row.sync === "conflict");
}

const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/**
 * Ce arata starea de sincronizare: in lucru, ceva de facut sau la zi.
 * send = cate modificari din DM asteapta sa plece (trimiterea e rapida, nu citeste 1C);
 * read = cate noutati sunt in 1C (citirea aduce tot nomenclatorul); parts le descrie pe fiecare.
 */
export function syncState(status) {
  if (status.running) {
    const mode = { check: "checking", send: "sending" }[status.running_action] ?? "running";
    return { mode, send: 0, read: 0, parts: [] };
  }
  const news = status.news_detail ?? {};
  const parts = [
    status.pending && `${count(status.pending, "produs", "produse")} de trimis`,
    status.errors && `${count(status.errors, "produs refuzat", "produse refuzate")} de 1C`,
    status.pending_groups && `${count(status.pending_groups, "grupă", "grupe")} de trimis`,
    status.pending_partners && `${count(status.pending_partners, "partener", "parteneri")} de trimis`,
    news.new_products && `${count(news.new_products, "produs nou", "produse noi")} în 1C`,
    news.names_changed && `${count(news.names_changed, "denumire schimbată", "denumiri schimbate")} în 1C`,
    news.new_partners && `${count(news.new_partners, "partener nou", "parteneri noi")} în 1C`,
  ].filter(Boolean);
  const [send, read] = [status.waiting ?? 0, status.news ?? 0];
  // Fara nicio sincronizare si nicio verificare nu stim cum sta 1C: citirea ramane oferita.
  const never = !status.job && !status.checked_at;
  return { mode: send > 0 || read > 0 || never ? "todo" : "idle", send, read, never, parts };
}

/** „acum 12 min”, pentru starea la zi. */
export function ago(value, now = new Date()) {
  if (!value) return "niciodată";
  const minutes = Math.floor((now - new Date(value)) / 60000);
  if (minutes < 1) return "acum";
  if (minutes < 60) return `acum ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `acum ${count(hours, "oră", "ore")}`;
  return `acum ${count(Math.floor(hours / 24), "zi", "zile")}`;
}

/** Actiunile din bara de sub lista: pe un rand ales, sau doar cele care merg pe mai multe. */
export function footActions(rows, act) {
  if (rows.length === 0) return [];
  const [row] = rows;
  if (rows.length > 1) {
    return [
      { label: "Mută în grupa…", onSelect: () => act.move(row) },
      ...(act.bulk ? [{ label: "Modifică în bloc…", onSelect: () => act.bulk(row) }] : []),
    ];
  }
  const last = row.disabled
    ? { label: "Reactivează", onSelect: () => act.setInactive(row, false) }
    : { label: row.in_1c ? "Inactiv" : "Șterge", danger: !row.in_1c, onSelect: () => act.askRemove(row) };
  return [
    { label: "Deschide", keys: "Enter", onSelect: () => act.startEdit(row) },
    { label: "Copiază", keys: "F9", onSelect: () => act.startCopy(row) },
    ...(act.card ? [{ label: "Fișa", onSelect: () => act.card(row) }] : []),
    ...(act.movement ? [{ label: "Mișcarea", keys: "F6", onSelect: () => act.movement(row) }] : []),
    { label: "Mută în grupa…", onSelect: () => act.move(row) },
    last,
  ];
}
