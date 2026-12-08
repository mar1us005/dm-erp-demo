import { describe, expect, it } from "vitest";
import { fold, parseQuery, rankRows, searchRows } from "./search.js";

const products = [
  { id: 1, code: "PRO.002538", name: "Case mATX Deepcool MATREXX 30 SI, w/o PSU, Black", price: 409, stock: 2 },
  { id: 2, code: "PRO.000050", name: "17\" Samsung SM 793DF, 70kHz, Ivory", price: 1500, stock: 0 },
  { id: 3, code: "PRO.001111", name: "MFD Canon i-Sensys MF3010", price: 3200, stock: 4 },
  { id: 4, code: "PRO.000777", name: "Carcasă PC Gamemax Silent Hill", price: 659, stock: 1 },
  { id: 5, code: "PRO.000901", name: "Monitor 24 inch LG", price: 2899, stock: 3, barcode: "8806098123456" },
];
const ids = (rows) => rows.map((row) => row.id);
const find = (text, extra) => ids(searchRows(products, text, ["code", "name", "barcode"], extra));

describe("cautarea", () => {
  it("nu tine cont de diacritice si litere mari", () => {
    expect(fold("Carcasă ȘINĂ")).toBe("carcasa sina");
    expect(find("carcasa")).toContain(4);
  });

  it("gaseste cuvintele in orice ordine", () => {
    expect(find("black matrexx 30")).toEqual([1]);
  });

  it("iarta o litera gresita sau doua inversate", () => {
    expect(find("samsnug")).toEqual([2]);
    expect(find("deepcol")).toEqual([1]);
    expect(find("monitr")).toEqual([5]);
  });

  it("nu iarta greseli la cuvinte scurte", () => {
    expect(find("lh")).toEqual([]);
  });

  it("gaseste modelul scris lipit sau despartit", () => {
    expect(find("mf3010")).toEqual([3]);
    expect(find("i sensys")).toEqual([3]);
    expect(find("isensys")).toEqual([3]);
  });

  it("gaseste codul scris pe scurt si codul de bare", () => {
    expect(find("2538")).toEqual([1]);
    expect(find("pro.2538")).toEqual([1]);
    expect(find("8806098123456")).toEqual([5]);
  });

  it("intelege tastatura ramasa pe rusa", () => {
    expect(find("ыфьыгтп")).toEqual([2]);
  });

  it("stie sinonimele", () => {
    expect(ids(searchRows(products, "корпус", ["name"]))).toEqual(expect.arrayContaining([1, 4]));
    expect(ids(searchRows(products, "imprimanta", ["name"]))).toEqual([3]);
  });

  it("pune intai codul exact, apoi inceputul de cuvant, apoi greselile", () => {
    const rows = [{ id: "a", name: "Mouse pad" }, { id: "b", name: "Mouse Logitech" }, { id: "c", name: "Mousse" }];
    expect(ids(rankRows(rows, "mouse", ["name"]))).toEqual(["a", "b", "c"]);
    expect(find("PRO.000050")[0]).toBe(2);
  });

  it("intelege pretul si stocul din text", () => {
    expect(parseQuery("monitor sub 3000 in stoc")).toEqual({ words: ["monitor"], max: 3000, min: null, stock: true });
    const extra = { priceOf: (row) => row.price, stockOf: (row) => row.stock };
    expect(find("sub 1000", extra)).toEqual([1, 4]);
    expect(find("peste 2000 in stoc", extra)).toEqual([3, 5]);
    expect(find("samsung in stoc", extra)).toEqual([]);
  });

  it("fara text intoarce tot, in aceeasi ordine", () => {
    expect(find("")).toEqual([1, 2, 3, 4, 5]);
  });
});
