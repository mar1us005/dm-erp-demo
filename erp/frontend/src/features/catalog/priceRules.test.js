import { describe, expect, it } from "vitest";
import { groupIds, groupOptions, inGroup, marketGap, newPrice, passes, roundNine } from "./priceRules.js";

describe("regulile ecranului de prețuri", () => {
  it("diferența față de piață, în procente", () => {
    expect(marketGap(3100, 2899)).toBe(7);
    expect(marketGap(2500, 2899)).toBe(-14);
    expect(marketGap(0, 2899)).toBeNull();
    expect(marketGap(3100, null)).toBeNull();
  });

  it("rotunjirea la 9", () => {
    expect(roundNine(2893)).toBe(2899);
    expect(roundNine(2899)).toBe(2899);
    expect(roundNine(2900.5)).toBe(2909);
    expect(roundNine(7)).toBe(7);
  });

  it("prețul nou după regulă", () => {
    const product = { sale_price: "3100", avg_cost: "2400" };
    expect(newPrice({ kind: "cost", value: 20 }, product, null)).toBe(2880);
    expect(newPrice({ kind: "cost", value: 20, nine: true }, product, null)).toBe(2889);
    expect(newPrice({ kind: "market", value: 10 }, product, 2899)).toBe(2889);
    expect(newPrice({ kind: "percent", value: -5 }, product, null)).toBe(2945);
    // Fără cost sau fără preț de piață regula nu are din ce socoti.
    expect(newPrice({ kind: "cost", value: 20 }, { sale_price: "10", avg_cost: null }, null)).toBeNull();
    expect(newPrice({ kind: "market", value: 10 }, product, null)).toBeNull();
  });

  it("filtrele rapide", () => {
    const row = { sale_price: "3100", avg_cost: "3200" };
    expect(passes("below", row, null)).toBe(true);
    expect(passes("none", { sale_price: "0" }, null)).toBe(true);
    expect(passes("dearer", row, 2899)).toBe(true);
    expect(passes("cheaper", { sale_price: "2500" }, 2899)).toBe(true);
    expect(passes("cheaper", row, 2899)).toBe(false);
    expect(passes("market", row, null)).toBe(false);
    expect(passes("", row, null)).toBe(true);
  });

  it("grupa aleasă cuprinde și subgrupele ei", () => {
    const groups = [{ id: 1, parent: null }, { id: 2, parent: 1 }, { id: 3, parent: null }];
    expect(inGroup(groups, 2, 1)).toBe(true);
    expect(inGroup(groups, 3, 1)).toBe(false);
    expect(inGroup(groups, null, 1)).toBe(false);
  });
});

describe("grupele pe niveluri", () => {
  const groups = [{ id: 3, name: "Zebra", parent: null }, { id: 1, name: "Monitoare", parent: null }, { id: 2, name: "BenQ", parent: 1 }, { id: 4, name: "27 inch", parent: 2 }];

  it("lista de ales arată subgrupele sub grupa lor, cu drumul întreg", () => {
    expect(groupOptions(groups).map((row) => [row.id, row.depth, row.path])).toEqual([
      [1, 0, "Monitoare"], [2, 1, "Monitoare / BenQ"], [4, 2, "Monitoare / BenQ / 27 inch"], [3, 0, "Zebra"],
    ]);
  });

  it("grupa aleasă și toate subgrupele ei, socotite o singură dată", () => {
    expect([...groupIds(groups, 1)].sort()).toEqual([1, 2, 4]);
    expect(groupIds(groups, "")).toBeNull();
  });
});
