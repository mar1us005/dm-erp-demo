import { rankRows } from "../../lib/search.js";
/* Calculele paginii de start, fara React, ca sa poata fi testate. */

const ORDER = ["danger", "warn", "info", "good"];
const NOTHING = "Nimic de rezolvat";

/* Lista „De rezolvat azi”: ce vine de la server plus anunturile e-Factura, 1C si copia de siguranta. */
export function mergeTodo(server, signals) {
  const items = [
    ...(server ?? []).map((item) => ({ tone: item.tone, text: item.text, amount: item.amount, action: item.action })),
    ...(signals ?? []).filter((signal) => signal.text !== NOTHING),
  ];
  if (!items.some((item) => item.tone !== "good")) items.unshift({ tone: "good", text: NOTHING });
  return items.sort((a, b) => ORDER.indexOf(a.tone) - ORDER.indexOf(b.tone));
}

/* Cresterea fata de aceleasi zile din luna trecuta, in procente intregi; null cand nu e cu ce compara. */
export function change(current, previous) {
  const before = Number(previous);
  if (!before) return null;
  return Math.round(((Number(current) - before) / Math.abs(before)) * 100);
}

/* Rezultatele cautarii intr-o singura lista, ca sagetile sa treaca prin toate grupele. */
export const GROUPS = [
  ["commands", "Comenzi"],
  ["products", "Produse"],
  ["serials", "Serii"],
  ["partners", "Parteneri"],
  ["documents", "Documente"],
];

export function flatten(results) {
  return GROUPS.flatMap(([group]) => (results?.[group] ?? []).map((item) => ({ group, item })));
}

/** Valoarea afisata la momentul t (0..1) cand o cifra urca de la `from` la `to`: porneste repede si se aseaza lin. */
export function countFrame(from, to, t) {
  const done = Math.max(0, Math.min(1, t));
  const eased = 1 - (1 - done) ** 3;
  return from + (to - from) * eased;
}

/* Comenzile din meniuri, pentru „Caută” (Ctrl+K): titlul, meniul din care vin (si submeniul), tasta si ce fac.
   Meniul „Ferestre” nu intra: ferestrele deschise se schimba mereu si au deja tastele lor. */
export function menuCommands(menus) {
  const out = [];
  const walk = (items, path) => {
    let section = "";
    for (const item of items ?? []) {
      if (!item || item.separator) continue;
      if (item.heading) { section = item.heading; continue; }
      const where = [...path, section].filter(Boolean).join(" → ");
      if (item.items) walk(item.items, [...path, item.title]);
      else if (item.run && !item.disabled) out.push({ id: `${where}/${item.title}`, title: item.title, path: where, keys: item.keys ?? "", run: item.run });
    }
  };
  for (const menu of menus ?? []) {
    if (menu && menu.title !== "Ferestre") walk(menu.items, [menu.title]);
  }
  return out;
}

/** Comenzile care se potrivesc cu textul (motorul comun: fara diacritice, greseli iertate); cele mai bune primele. */
export function matchCommands(commands, text, limit = 6) {
  if (!String(text ?? "").trim()) return [];
  return rankRows(commands, text, ["title", "path"]).slice(0, limit);
}
