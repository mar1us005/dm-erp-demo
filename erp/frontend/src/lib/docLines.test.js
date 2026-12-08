import { describe, expect, it } from "vitest";
import { findLine, matchPasted, parsePasted, pickLines, removeLines } from "./docLines.js";

describe("parsePasted", () => {
  it("citeste randurile copiate din Excel: cod, cantitate, pret", () => {
    expect(parsePasted("LAP-1\t2\t9000\r\nMON-24\t1,5\t2 500,50\n\n")).toEqual([
      { code: "LAP-1", qty: "2", price: "9000" }, { code: "MON-24", qty: "1.5", price: "2500.50" },
    ]);
  });

  it("merge si cu punct si virgula, fara pret sau fara cantitate", () => {
    expect(parsePasted("LAP-1;3\nMON-24")).toEqual([{ code: "LAP-1", qty: "3", price: "" }, { code: "MON-24", qty: "1", price: "" }]);
  });

  it("sare peste antet si peste cantitatile care nu sunt numere", () => {
    expect(parsePasted("Cod\tCantitate\tPret\nLAP-1\t2\t10")).toEqual([{ code: "LAP-1", qty: "2", price: "10" }]);
  });
});

describe("matchPasted", () => {
  const products = [{ id: 1, code: "LAP-1", barcode: "594000" }, { id: 2, code: "MON-24", barcode: "" }, { id: 3, code: "OLD", disabled: true }];

  it("gaseste produsul dupa cod sau cod de bare si spune ce nu a gasit", () => {
    const rows = [{ code: "lap-1", qty: "2", price: "" }, { code: "594000", qty: "1", price: "5" }, { code: "XX", qty: "1", price: "" }, { code: "OLD", qty: "1", price: "" }];
    expect(matchPasted(rows, products)).toEqual({
      found: [{ product: 1, qty: "2", price: "" }, { product: 1, qty: "1", price: "5" }], missing: ["XX", "OLD"],
    });
  });
});

describe("findLine", () => {
  const names = { 1: { code: "LAP-1", name: "Laptop" }, 2: { code: "MON-24", name: "Monitor 24" }, 3: { code: "LAP-2", name: "Laptop mare" } };
  const lines = [{ product: 1 }, { product: 2, note: "pentru birou" }, { product: 3 }];
  const productOf = (id) => names[id];

  it("sare la urmatorul rand care se potriveste si o ia de la capat", () => {
    expect(findLine(lines, productOf, "lap", -1)).toBe(0);
    expect(findLine(lines, productOf, "lap", 0)).toBe(2);
    expect(findLine(lines, productOf, "lap", 2)).toBe(0);
    expect(findLine(lines, productOf, "birou", 0)).toBe(1);
    expect(findLine(lines, productOf, "nimic", 0)).toBe(-1);
    expect(findLine(lines, productOf, "", 0)).toBe(-1);
  });
});

describe("randuri alese", () => {
  it("scoate randurile alese si pastreaza ordinea celorlalte", () => {
    expect(removeLines(["a", "b", "c", "d"], new Set([1, 3]))).toEqual(["a", "c"]);
  });

  it("alege cu Ctrl si cu Shift", () => {
    expect([...pickLines(new Set([0]), 0, 2, { ctrl: true })]).toEqual([0, 2]);
    expect([...pickLines(new Set([0, 2]), 0, 2, { ctrl: true })]).toEqual([0]);
    expect([...pickLines(new Set([1]), 1, 3, { shift: true })]).toEqual([1, 2, 3]);
    expect([...pickLines(new Set([1, 2]), 1, 4, {})]).toEqual([4]);
  });
});
