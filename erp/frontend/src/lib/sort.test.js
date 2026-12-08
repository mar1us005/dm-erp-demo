import { describe, expect, it } from "vitest";
import { compareValues, nextSort, sortRows } from "./sort.js";
import { byVendor } from "../features/catalog/Reorder.jsx";
import { reordered } from "../features/catalog/PriceGrids.jsx";
import { contractsFor } from "../features/reconcile/Contracts.jsx";

describe("sortarea listelor", () => {
  it("compara numere ca numere, text in ordinea romaneasca, golurile la coada", () => {
    expect([10, 9, 100].sort(compareValues)).toEqual([9, 10, 100]);
    expect(["Țară", "Sare", "Șase", "Apă"].sort(compareValues)).toEqual(["Apă", "Sare", "Șase", "Țară"]);
    expect(["b", "", null, "a"].sort(compareValues)).toEqual(["a", "b", "", null]);
    expect(compareValues("2.400,00", "85,00")).not.toBe(0);
  });

  it("schimba directia la al doilea clic pe aceeasi coloana", () => {
    expect(nextSort({ key: "name", direction: "asc" }, "name")).toEqual({ key: "name", direction: "desc" });
    expect(nextSort({ key: "name", direction: "desc" }, "code")).toEqual({ key: "code", direction: "asc" });
    expect(sortRows([{ n: 2 }, { n: 1 }], "n", "desc").map((r) => r.n)).toEqual([2, 1]);
    expect(sortRows([{ n: 2 }, { n: 1 }], "", "asc").map((r) => r.n)).toEqual([2, 1]);
  });
});

describe("de comandat", () => {
  it("face cate o intrare pentru fiecare furnizor", () => {
    const rows = [{ id: 1, vendor: 7 }, { id: 2, vendor: 7 }, { id: 3, vendor: 9 }, { id: 4, vendor: null }, { id: 5, vendor: 9 }];
    const chosen = { 1: "2", 2: "1", 3: "5", 4: "1" };
    const vendorOf = (row) => (row.id === 2 ? "9" : row.vendor ? String(row.vendor) : "");
    expect(byVendor(rows, chosen, vendorOf)).toEqual([
      { partner: 7, items: [{ product: 1, qty: "2" }] },
      { partner: 9, items: [{ product: 2, qty: "1" }, { product: 3, qty: "5" }] },
      { partner: null, items: [{ product: 4, qty: "1" }] },
    ]);
  });
});

describe("grilele de pret", () => {
  const grids = [{ id: 1, is_default: true, order: 0 }, { id: 2, order: 1 }, { id: 3, order: 2 }, { id: 4, order: 3 }];
  it("muta o grila si renumeroteaza doar ce s-a schimbat", () => {
    expect(reordered(grids, 0, 1)).toEqual([{ id: 3, order: 1 }, { id: 2, order: 2 }]);
    expect(reordered(grids, 0, -1)).toEqual([]);
    expect(reordered(grids, 2, 1)).toEqual([]);
  });
});

describe("contractele", () => {
  const today = new Date("2026-11-17T10:00:00");
  const contracts = [{ id: 1, closed: false, ends: "2026-11-20" }, { id: 2, closed: false, ends: "2027-06-01" }, { id: 3, closed: true, ends: "2026-01-01" }];
  it("filtreaza active, care expira si inchise", () => {
    expect(contractsFor(contracts, "open").map((c) => c.id)).toEqual([1, 2]);
    expect(contractsFor(contracts, "soon", today).map((c) => c.id)).toEqual([1]);
    expect(contractsFor(contracts, "closed").map((c) => c.id)).toEqual([3]);
  });
});

describe("rândurile fără valoare", () => {
  it("stau la coadă și la sortarea descrescătoare", () => {
    const rows = [{ v: null }, { v: 5 }, { v: "" }, { v: 12 }];
    expect(sortRows(rows, "v", "desc").map((row) => row.v)).toEqual([12, 5, null, ""]);
    expect(sortRows(rows, "v", "asc").map((row) => row.v)).toEqual([5, 12, null, ""]);
  });
});
