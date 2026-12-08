import { describe, expect, it } from "vitest";
import { inState, periodOf, previousPeriod, stateCounts, totalsByType, withoutCommon } from "./journalView.js";

describe("perioada rapida", () => {
  it("da capetele perioadei pentru ziua de lucru", () => {
    expect(periodOf("today", "2026-11-17")).toEqual(["2026-11-17", "2026-11-17"]);
    expect(periodOf("week", "2026-11-17")).toEqual(["2026-11-16", "2026-11-22"]);
    expect(periodOf("month", "2026-11-17")).toEqual(["2026-11-01", "2026-11-30"]);
    expect(periodOf("quarter", "2026-11-17")).toEqual(["2026-10-01", "2026-12-31"]);
    expect(periodOf("year", "2026-11-17")).toEqual(["2026-01-01", "2026-12-31"]);
    expect(periodOf("week", "2026-11-22")).toEqual(["2026-11-16", "2026-11-22"]);
  });
});

describe("perioada dinainte", () => {
  it("are aceeasi lungime si se termina cu o zi inainte", () => {
    expect(previousPeriod("2026-11-01", "2026-11-30")).toEqual(["2026-10-02", "2026-10-31"]);
    expect(previousPeriod("2026-11-17", "2026-11-17")).toEqual(["2026-11-16", "2026-11-16"]);
    expect(previousPeriod("2026-01-01", "2026-01-07")).toEqual(["2025-12-25", "2025-12-31"]);
  });
});

describe("starea documentelor", () => {
  const rows = [
    { id: 1, doc_type: "invoice", status: "draft", flow: "", total: "10" },
    { id: 2, doc_type: "invoice", status: "draft", flow: "warehouse", total: "20" },
    { id: 3, doc_type: "invoice", status: "posted", paid: false, total: "30" },
    { id: 4, doc_type: "invoice", status: "posted", paid: true, total: "40" },
    { id: 5, doc_type: "receipt", status: "posted", total: "50" },
  ];

  it("desparte ciornele de cele trimise la depozit si facturile neplatite de restul", () => {
    const ids = (code) => rows.filter((row) => inState(row, code)).map((row) => row.id);
    expect(ids("draft")).toEqual([1]);
    expect(ids("warehouse")).toEqual([2]);
    expect(ids("posted")).toEqual([3, 4, 5]);
    expect(ids("unpaid")).toEqual([3]);
    // Factura acoperita de avansul clientului nu mai e de incasat, chiar fara bifa „platita”.
    expect(inState({ status: "posted", doc_type: "invoice", paid: false, owed: "0.00" }, "unpaid")).toBe(false);
    expect(inState({ status: "posted", doc_type: "invoice", paid: false, owed: "50.00" }, "unpaid")).toBe(true);
    expect(ids("")).toEqual([1, 2, 3, 4, 5]);
  });

  it("numara fiecare stare", () => {
    expect(stateCounts(rows)).toEqual({ "": 5, draft: 1, warehouse: 1, posted: 3, unpaid: 1 });
  });

  it("aduna totalurile pe tip, cele mai mari intai", () => {
    expect(totalsByType(rows, (code) => ({ invoice: "Factură", receipt: "Intrare" })[code])).toEqual([
      { code: "invoice", title: "Factură", count: 4, total: 100 }, { code: "receipt", title: "Intrare", count: 1, total: 50 },
    ]);
  });
});

describe("withoutCommon", () => {
  it("scoate actiunile pe care le pune lista si nu lasa linii despartitoare goale", () => {
    const item = (label) => ({ label });
    const items = [item("Deschide"), item("Înregistrează"), "-", item("Copiază"), "-", item("Tipărește"), "-", item("Șterge")];
    expect(withoutCommon(items).map((x) => (x === "-" ? "-" : x.label))).toEqual(["Înregistrează", "-", "Tipărește"]);
  });
});
