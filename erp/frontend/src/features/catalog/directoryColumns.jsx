/* Coloanele si bucatile mici de afisare ale listelor din Nomenclatoare (produse, agenti, ...), fara starea listei. */
import React, { useEffect, useRef, useState } from "react";
import { listPref, setListPref } from "../../lib/listPrefs.js";
import { money } from "../../lib/format.js";
import { FISCAL_ISSUES, SYNC_STATES, usedAs } from "./directoryActions.js";
import { overLimit } from "../partners/clients.js";
import { shownDate as day } from "../../lib/dateText.js";

export const KINDS = {
  products: { url: "/api/products/", groups: "/api/product-groups/", one: "produs", many: "produse", the: "Produsul", root: "Toate produsele" },
  partners: { url: "/api/partners/", groups: "/api/partner-groups/", one: "agent", many: "agenți", the: "Agentul", root: "Toți agenții" },
};

export const capital = (text) => `${text[0].toUpperCase()}${text.slice(1)}`;
export const qty = (value) => Number(value ?? 0).toLocaleString("ro-MD", { maximumFractionDigits: 3 });
/* Eticheta din arbore: grupa e si dosar in 1C (la zi sau de trimis) sau exista doar in DM. */
export const groupBadge = (group) => {
  // Aproape totul e „doar DM”: eticheta apare doar la dosarele din 1C, ca sa nu incarce arborele.
  if (!group.in_1c) return null;
  if (group.onec_dirty || !group.code_1c) return <span className="dot sync" title="Se trimite în 1C la următoarea sincronizare" aria-label="de trimis în 1C" />;
  return <span className="dot ok" title={`Dosar în 1C: ${group.code_1c}`} aria-label="dosar în 1C" />;
};
// Denumirea primeste cel putin atat loc; cu multe coloane lista se deruleaza orizontal, nu taie numele.
export const NAME_WIDTH = 380;
export const inactiveTag = (p) => (
  <>
    <span title={p.name}>{p.name}</span>
    {p.disabled && <span className="tag">inactiv</span>}
  </>
);
/* Starea fata de 1C, pe fiecare produs: punct colorat si un cuvant, cu explicatia la trecerea cu mouse-ul. */
export const syncCell = (p) => {
  const state = SYNC_STATES[p.sync];
  if (!state) return null;
  return (
    <span className="sync-cell" title={p.sync === "error" && p.sync_message ? p.sync_message : state[2]}>
      <span className={`dot ${state[0]}`} aria-hidden="true" />{state[1]}
    </span>
  );
};
export const fiscalCell = (p) => {
  const issue = FISCAL_ISSUES[p.fiscal_issue];
  return <>{p.fiscal_code || "—"}{issue && <span className="tag warn" title={issue[1]}>{issue[0]}</span>}</>;
};
/* Soldul din 1C intr-o singura cifra: pozitiv = partenerul ne datoreaza (221), negativ = noi datoram (521). */
export const onecBalance = (p) => (p.onec_receivable == null && p.onec_payable == null ? null : Number(p.onec_receivable ?? 0) - Number(p.onec_payable ?? 0));
export const differs = (p) => p.onec_qty != null && Number(p.onec_qty) !== Number(p.stock ?? 0);

export const COLUMNS = {
  products: [
    { key: "code", title: "Cod", width: "150px" },
    { key: "name", title: "Denumire", render: inactiveTag },
    // Pretul de vanzare se vede mereu: e primul lucru cautat in lista de produse.
    { key: "sale_price", title: "Preț vânzare", num: true, width: "140px", blank: (p) => !Number(p.sale_price), render: (p) => (Number(p.sale_price) ? money(p.sale_price) : "—") },
    { key: "sync", title: "1C", width: "130px", when: "sync", render: syncCell, text: (p) => SYNC_STATES[p.sync]?.[1] ?? "" },
    {
      key: "stock", title: "Stoc", num: true, width: "120px", when: "stock",
      render: (p) => <span title={(p.stock_by_warehouse ?? []).map((w) => `${w.warehouse}: ${qty(w.qty)}`).join("\n") || "Nu este pe stoc"}>{qty(p.stock)}</span>,
    },
    { key: "reserved", title: "Rezervat", num: true, width: "110px", when: "stock", blank: (p) => !Number(p.reserved), render: (p) => (Number(p.reserved) ? qty(p.reserved) : "—") },
    {
      key: "available", title: "Disponibil", num: true, width: "120px", when: "stock",
      render: (p) => <span className={p.min_stock != null && Number(p.available) < Number(p.min_stock) ? "differs" : ""} title={p.min_stock != null ? `Stoc minim: ${qty(p.min_stock)}` : ""}>{qty(p.available)}</span>,
    },
    { key: "avg_cost", title: "Cost mediu", num: true, width: "140px", when: "cost", blank: (p) => p.avg_cost == null, render: (p) => (p.avg_cost == null ? "—" : money(p.avg_cost)) },
    {
      key: "last_in_date", title: "Ultima intrare", width: "190px", when: "cost", blank: (p) => !p.last_in_date,
      text: (p) => (p.last_in_date ? `${day(p.last_in_date)}, ${p.last_in_price ?? ""}` : ""),
      render: (p) => (p.last_in_date ? <>{day(p.last_in_date)}{p.last_in_price != null && <span className="muted"> · {money(p.last_in_price)}</span>}</> : "—"),
    },
    {
      key: "onec_qty", title: "Cant. 1C", num: true, width: "120px", when: "onec",
      render: (p) => <span className={differs(p) ? "differs" : ""} title={differs(p) ? `În DM: ${qty(p.stock)}` : ""}>{p.onec_qty == null ? "—" : qty(p.onec_qty)}</span>,
    },
    { key: "onec_cost_vat", title: "Cost unitar 1C cu TVA", num: true, width: "180px", when: "onecCost", render: (p) => (p.onec_cost_vat == null ? "—" : money(p.onec_cost_vat)) },
  ],
  partners: [
    { key: "name", title: "Denumire", render: inactiveTag },
    { key: "fiscal_code", title: "Cod fiscal", width: "230px", render: fiscalCell },
    {
      key: "balance", title: "Sold", num: true, width: "140px",
      render: (p) => (p.balance == null || !Number(p.balance) ? "—"
        : <span className={overLimit(p) ? "differs" : ""} title={overLimit(p) ? `Peste limita de credit de ${money(p.credit_limit)}` : Number(p.balance) > 0 ? "Ne datorează" : "Îi datorăm"}>{money(p.balance)}</span>),
    },
    { key: "sync", title: "1C", width: "130px", when: "sync", render: syncCell, text: (p) => SYNC_STATES[p.sync]?.[1] ?? "" },
    { key: "used_as", title: "Folosit ca", width: "160px", when: "stock", render: (p) => usedAs(p.used_as), text: (p) => usedAs(p.used_as) },
    { key: "credit_limit", title: "Limită", num: true, width: "130px", when: "stock", render: (p) => (p.credit_limit ? money(p.credit_limit) : "—") },
    {
      key: "onec_balance", title: "Sold 1C", num: true, width: "150px", when: "onec",
      text: (p) => onecBalance(p),
      render: (p) => {
        const value = onecBalance(p);
        if (value == null) return "—";
        return <span className={value < 0 ? "differs" : ""} title={value < 0 ? "Datorăm partenerului" : value > 0 ? "Partenerul ne datorează" : ""}>{money(value)}</span>;
      },
    },
  ],
};

export const DEFAULT_PREFS = {
  stock: false, cost: false, onec: false, diff: false, issues: false, unsynced: false, quick: "", debt: false, over: false,
  sort: { key: "name", dir: "asc" },
};

/* Vederea, filtrele si sortarea stau pe cont si il urmeaza pe om; copia de pe calculator ramane pentru lucrul fara retea. */
export function usePrefs(kind) {
  const key = `dm-directory-${kind}`;
  const [prefs, setPrefs] = useState(() => {
    try {
      return { ...DEFAULT_PREFS, ...JSON.parse(localStorage.getItem(key) || "{}"), ...listPref(`directory-${kind}`, "view", {}) };
    } catch {
      return DEFAULT_PREFS;
    }
  });
  const first = useRef(true);
  useEffect(() => {
    try { localStorage.setItem(key, JSON.stringify(prefs)); } catch { /* fara memorie locala lista merge la fel */ }
    if (first.current) first.current = false;
    else setListPref(`directory-${kind}`, "view", prefs);
  }, [key, kind, prefs]);
  return [prefs, setPrefs];
}

/** Grupa id este chiar grupa aleasa sau o subgrupa a ei. */
export function isInside(groups, id, ancestor) {
  const parents = new Map(groups.map((g) => [g.id, g.parent ?? null]));
  for (let node = id; node != null; node = parents.get(node)) if (node === ancestor) return true;
  return false;
}

export function dragLabel(count, meta) {
  const ghost = document.createElement("div");
  ghost.className = "drag-ghost";
  ghost.textContent = count === 1 ? `1 ${meta.one}` : `${count} ${meta.many}`;
  document.body.appendChild(ghost);
  setTimeout(() => ghost.remove(), 0);
  return ghost;
}
