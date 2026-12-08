import { ago, footActions, syncState, unsynced, withValues } from "./directoryActions.js";
import { describe, expect, it } from "vitest";
import { countByGroup, quickFilter, toCsv, groupOptions, listCaption, listTotals, usedAs, nextRow, nextSort, pickRows, rowActions, selectable, sortRows, visibleRows } from "./directoryActions.js";

const act = new Proxy({}, { get: () => () => {} });
const labels = (row) => rowActions(row, act, { isProducts: true }).filter((i) => i !== "-").map((i) => i.label);

describe("rowActions", () => {
  it("propune stergerea doar pentru ce nu e in 1C", () => {
    expect(labels({ id: 1 })).toContain("Șterge");
    expect(labels({ id: 1, in_1c: true })).toContain("Marchează ca inactiv");
    expect(labels({ id: 1, in_1c: true })).not.toContain("Șterge");
  });

  it("un rand inactiv se poate reactiva", () => {
    expect(labels({ id: 1, disabled: true, in_1c: true })).toContain("Reactivează");
  });

  it("are deschidere, produs nou si copiere", () => {
    expect(labels({ id: 1 }).slice(0, 3)).toEqual(["Deschide", "Produs nou", "Copiază ca nou"]);
  });

  it("mișcarea produsului stă lângă fișă, cu F6", () => {
    const items = rowActions({ id: 1 }, act, { isProducts: true }).filter((i) => i !== "-");
    const at = items.findIndex((i) => i.label === "Mișcarea produsului");
    expect(items[at - 1].label).toBe("Fișa produsului");
    expect(items[at].keys).toBe("F6");
    expect(rowActions({ id: 1 }, { ...act, movement: null, card: () => {} }, { isProducts: false }).some((i) => i.label === "Mișcarea produsului")).toBe(false);
  });
});

describe("nextRow", () => {
  const rows = [{ id: 5 }, { id: 7 }, { id: 9 }];
  it("merge in jos si in sus fara sa iasa din lista", () => {
    expect(nextRow(rows, 5, 1)).toBe(7);
    expect(nextRow(rows, 9, 1)).toBe(9);
    expect(nextRow(rows, 5, -1)).toBe(5);
    expect(nextRow(rows, null, 1)).toBe(5);
    expect(nextRow([], null, 1)).toBe(null);
  });
});

describe("groupOptions", () => {
  it("pastreaza ordinea arborelui", () => {
    const groups = [{ id: 2, name: "CPU", parent: 1 }, { id: 1, name: "Componente", parent: null }, { id: 3, name: "Monitoare", parent: null }];
    expect(groupOptions(groups).map((g) => [g.name, g.depth])).toEqual([["Componente", 0], ["CPU", 1], ["Monitoare", 0]]);
  });
});

describe("selectable", () => {
  it("ascunde inactivele, dar nu pe cel deja ales", () => {
    const rows = [{ id: 1 }, { id: 2, disabled: true }, { id: 3, disabled: true }];
    expect(selectable(rows, "2").map((r) => r.id)).toEqual([1, 2]);
  });
});


describe("sortRows", () => {
  const rows = [{ id: 1, name: "Ștecher", stock: "10.000" }, { id: 2, name: "anod", stock: "2.000" }, { id: 3, name: "Bec", stock: null }];
  it("sorteaza textul alfabetic, fara sa tina cont de majuscule", () => {
    expect(sortRows(rows, "name", "asc").map((r) => r.id)).toEqual([2, 3, 1]);
  });
  it("sorteaza cifrele ca numere si lasa golurile la sfarsit", () => {
    expect(sortRows(rows, "stock", "asc").map((r) => r.id)).toEqual([2, 1, 3]);
    expect(sortRows(rows, "stock", "desc").map((r) => r.id)).toEqual([1, 2, 3]);
  });
  it("al doilea clic inverseaza", () => {
    expect(nextSort({ key: "name", dir: "asc" }, "name")).toEqual({ key: "name", dir: "desc" });
    expect(nextSort({ key: "name", dir: "desc" }, "code")).toEqual({ key: "code", dir: "asc" });
  });
});

describe("pickRows", () => {
  const rows = [{ id: 1 }, { id: 2 }, { id: 3 }, { id: 4 }];
  it("clic simplu alege unul, Ctrl adauga, Shift ia intervalul", () => {
    expect([...pickRows(rows, new Set([1]), 1, 3, {})]).toEqual([3]);
    expect([...pickRows(rows, new Set([1]), 1, 3, { ctrl: true })]).toEqual([1, 3]);
    expect([...pickRows(rows, new Set([1, 3]), 3, 3, { ctrl: true })]).toEqual([1]);
    expect([...pickRows(rows, new Set([2]), 2, 4, { shift: true })]).toEqual([2, 3, 4]);
  });
});

describe("visibleRows", () => {
  const rows = [
    { id: 1, stock: "5.000", onec_qty: "5.000" },
    { id: 2, stock: "0.000", onec_qty: "3.000" },
    { id: 3, stock: "2.000", onec_qty: null },
    { id: 4, stock: "0.000", onec_qty: null },
  ];
  const ids = (filter) => visibleRows(rows, filter).map((r) => r.id);
  it("fara butoane arata tot nomenclatorul", () => expect(ids({})).toEqual([1, 2, 3, 4]));
  it("Stoc arata doar ce e pe stoc in DM, nu si ce e doar in 1C", () => expect(ids({ stock: true })).toEqual([1, 3]));
  it("1C arata doar ce are sold in contabilitate", () => expect(ids({ onec: true })).toEqual([1, 2]));
  it("Stoc si 1C arata oricare", () => expect(ids({ stock: true, onec: true })).toEqual([1, 2, 3]));
  it("Doar diferente lasa nepotrivirile", () => expect(ids({ stock: true, onec: true, diff: true })).toEqual([2, 3]));
});

describe("countByGroup si listCaption", () => {
  it("numara pe grupa si descrie filtrul", () => {
    expect([...countByGroup([{ group: 1 }, { group: 1 }, { group: null }])]).toEqual([[1, 2], [null, 1]]);
    expect(listCaption(214, { stock: true }, "produse")).toBe("214 produse pe stoc în DM");
    expect(listCaption(774, { onec: true }, "produse")).toBe("774 produse cu sold în 1C");
  });
});

describe("listTotals si usedAs", () => {
  const rows = [
    { stock: "2", avg_cost: "100", onec_qty: "3", onec_value: "360" },
    { stock: "0", avg_cost: null, onec_qty: "1", onec_value: "120" },
  ];

  it("aduna bucatile si valoarea din DM si 1C", () => {
    expect(listTotals(rows, { stock: true, onec: true }, true)).toEqual(["în DM 2 buc, 200,00 MDL", "în 1C 4 buc, 480,00 MDL"]);
  });

  it("fara drept de cost arata doar bucatile", () => {
    expect(listTotals(rows, { stock: false, onec: true }, false)).toEqual(["în 1C 4 buc"]);
  });

  it("spune cum a lucrat partenerul cu noi", () => {
    expect(usedAs(["client", "vendor"])).toBe("Client, Furnizor");
    expect(usedAs([])).toBe("fără documente");
  });
});

describe("quickFilter si toCsv", () => {
  const today = new Date("2026-11-09T12:00:00");
  const rows = [
    { id: 1, group: null, stock: "2", available: "2", last_move: "2026-01-01", min_stock: "5" },
    { id: 2, group: 3, stock: "4", available: "1", last_move: "2026-11-01", min_stock: null },
    { id: 3, group: 3, stock: "0", available: "0", last_move: "2025-01-01", min_stock: "1" },
  ];

  it("gaseste produsele fara grupa, nemiscate si sub minim", () => {
    expect(quickFilter(rows, "no_group", today).map((r) => r.id)).toEqual([1]);
    expect(quickFilter(rows, "idle", today).map((r) => r.id)).toEqual([1]);
    expect(quickFilter(rows, "below_min", today).map((r) => r.id)).toEqual([1, 3]);
    expect(quickFilter(rows, "", today)).toHaveLength(3);
  });

  it("face un CSV pe care Excel il deschide corect", () => {
    const csv = toCsv(
      [{ key: "name", title: "Denumire" }, { key: "qty", title: "Cant.", num: true }],
      [{ name: 'Laptop 15.6"; i5', qty: "2.500" }],
    );
    expect(csv).toBe('﻿Denumire;Cant.\r\n"Laptop 15.6""; i5";2,500');
  });

  it("nu lasa Excel sa ruleze formule din texte", () => {
    const csv = toCsv([{ key: "name", title: "Denumire" }, { key: "qty", title: "Cant.", num: true }], [{ name: "=HYPERLINK(1)", qty: "-2" }]);
    expect(csv.split("\r\n")[1]).toBe("'=HYPERLINK(1);-2");
  });
});

describe("coloanele listei", () => {
  it("coloanele fara nicio valoare nu se arata", () => {
    const columns = [{ key: "name" }, { key: "reserved", blank: (p) => !Number(p.reserved) }, { key: "avg_cost", blank: (p) => p.avg_cost == null }];
    const rows = [{ reserved: 0, avg_cost: "5" }, { reserved: null, avg_cost: null }];
    expect(withValues(columns, rows).map((c) => c.key)).toEqual(["name", "avg_cost"]);
    expect(withValues(columns, []).map((c) => c.key)).toEqual(["name", "reserved", "avg_cost"]);
  });
});

describe("starea fata de 1C", () => {
  it("filtrul arata doar ce nu e la zi", () => {
    const rows = [{ id: 1, sync: "ok" }, { id: 2, sync: "pending" }, { id: 3, sync: "excluded" }, { id: 4, sync: "error" }, { id: 5, sync: "conflict" }];
    expect(unsynced(rows).map((r) => r.id)).toEqual([2, 4, 5]);
  });

  it("butonul apare doar cand e ceva de facut", () => {
    const idle = { waiting: 0, news: 0, conflicts: [], job: { finished_at: "2026-11-13T10:00:00Z" }, checked_at: "2026-11-13T10:00:00Z" };
    expect(syncState(idle)).toMatchObject({ mode: "idle", send: 0, read: 0, parts: [] });
    expect(syncState({ ...idle, waiting: 3, pending: 2, pending_groups: 1 }))
      .toMatchObject({ mode: "todo", send: 3, read: 0, parts: ["2 produse de trimis", "1 grupă de trimis"] });
    expect(syncState({ ...idle, news: 2, news_detail: { new_products: 1, names_changed: 1, new_partners: 0 } }))
      .toMatchObject({ mode: "todo", send: 0, read: 2, parts: ["1 produs nou în 1C", "1 denumire schimbată în 1C"] });
    expect(syncState({ ...idle, running: true, running_action: "check" }).mode).toBe("checking");
    expect(syncState({ ...idle, running: true, running_action: "send" }).mode).toBe("sending");
    expect(syncState({ ...idle, running: true, running_action: "sync" }).mode).toBe("running");
    expect(syncState({ ...idle, job: null, checked_at: null })).toMatchObject({ mode: "todo", send: 0, never: true });
  });

  it("spune de cand e la zi", () => {
    const now = new Date("2026-11-13T12:00:00Z");
    expect(ago("2026-11-13T11:59:40Z", now)).toBe("acum");
    expect(ago("2026-11-13T11:48:00Z", now)).toBe("acum 12 min");
    expect(ago("2026-11-13T09:00:00Z", now)).toBe("acum 3 ore");
    expect(ago("2026-11-11T09:00:00Z", now)).toBe("acum 2 zile");
    expect(ago(null, now)).toBe("niciodată");
  });
});

describe("actiunile pe selectie", () => {
  const act = { startEdit() {}, startCopy() {}, askRemove() {}, setInactive() {}, move() {}, card() {}, movement() {}, bulk() {} };
  it("un rand ales: ce poti face cu el", () => {
    expect(footActions([{ id: 1, in_1c: true }], act).map((a) => a.label)).toEqual(["Deschide", "Copiază", "Fișa", "Mișcarea", "Mută în grupa…", "Inactiv"]);
    expect(footActions([{ id: 1 }], { ...act, card: null, movement: null }).map((a) => a.label)).toEqual(["Deschide", "Copiază", "Mută în grupa…", "Șterge"]);
    expect(footActions([{ id: 1, disabled: true }], act).at(-1).label).toBe("Reactivează");
  });
  it("mai multe randuri: doar ce merge pe toate", () => {
    expect(footActions([{ id: 1 }, { id: 2 }], act).map((a) => a.label)).toEqual(["Mută în grupa…", "Modifică în bloc…"]);
    expect(footActions([], act)).toEqual([]);
  });
});
