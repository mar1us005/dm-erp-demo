import { describe, expect, it } from "vitest";
import { recentDocuments, rememberDocument } from "./recent.js";
import { clearWorkDate, setWorkDate, shownDay, workDate } from "./workDate.js";

function memory() {
  const data = new Map();
  return { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)), removeItem: (k) => data.delete(k) };
}

describe("data de lucru", () => {
  it("este azi pana cand administratorul alege alta zi", () => {
    const store = memory();
    expect(workDate(store, "2026-11-17")).toBe("2026-11-17");
    expect(setWorkDate("2026-11-14", store, "2026-11-17")).toBe("2026-11-14");
    expect(workDate(store, "2026-11-17")).toBe("2026-11-14");
  });

  it("revine la azi cand alegi azi, nimic sau ceva ce nu e o zi", () => {
    const store = memory();
    setWorkDate("2026-11-14", store, "2026-11-17");
    expect(setWorkDate("2026-11-17", store, "2026-11-17")).toBe("2026-11-17");
    setWorkDate("2026-11-14", store, "2026-11-17");
    expect(setWorkDate("ieri", store, "2026-11-17")).toBe("2026-11-17");
    setWorkDate("2026-11-14", store, "2026-11-17");
    clearWorkDate(store);
    expect(workDate(store, "2026-11-17")).toBe("2026-11-17");
  });

  it("se arata ca zi.luna.an", () => {
    expect(shownDay("2026-11-14")).toBe("14.11.2026");
  });
});

describe("documente recente", () => {
  it("tine cel mai nou primul, fara dubluri, cel mult opt", () => {
    const store = memory();
    for (let id = 1; id <= 10; id += 1) rememberDocument("ana", { docId: id, docType: "invoice", title: `FAC-${id}` }, store);
    rememberDocument("ana", { docId: 5, docType: "invoice", title: "FAC-5 nou" }, store);
    const rows = recentDocuments("ana", store);
    expect(rows).toHaveLength(8);
    expect(rows[0]).toEqual({ docId: 5, docType: "invoice", title: "FAC-5 nou" });
    expect(rows.filter((row) => row.docId === 5)).toHaveLength(1);
  });

  it("este separata pe utilizator si rezista la date stricate", () => {
    const store = memory();
    rememberDocument("ana", { docId: 1, docType: "invoice", title: "FAC-1" }, store);
    expect(recentDocuments("ion", store)).toEqual([]);
    store.setItem("erp-recent-ion", "{stricat");
    expect(recentDocuments("ion", store)).toEqual([]);
    expect(rememberDocument("ana", { docType: "invoice", title: "nou" }, store)).toHaveLength(1);
  });
});
