import { describe, expect, it } from "vitest";
import { addToBasket, docTotals, groupPaths, groupWithChildren, lineProfit, lineSums, moveLine, panelWidth, priceFromCost, proposedContract, rateChoices, searchRows, unitCost } from "./lines.js";

describe("randurile documentului, cu pretul cu TVA inclus", () => {
  it("scoate TVA din suma, nu il adauga", () => {
    expect(lineSums({ qty: "2", price: "120", vat_rate: "20" })).toEqual({ gross: 240, vat: 40, net: 200, discount: 0, foreign: 240 });
  });

  it("fara TVA suma ramane intreaga", () => {
    expect(lineSums({ qty: "3", price: "10", vat_rate: "0" })).toEqual({ gross: 30, vat: 0, net: 30, discount: 0, foreign: 30 });
  });

  it("reducerea scade totalul inainte de TVA", () => {
    expect(lineSums({ qty: "1", price: "1200", vat_rate: "20", discount: "10" })).toEqual({ gross: 1080, vat: 180, net: 900, discount: 120, foreign: 1080 });
  });

  it("aduna totalurile documentului", () => {
    const totals = docTotals([{ qty: "1", price: "120", vat_rate: "20" }, { qty: "2", price: "54", vat_rate: "8" }]);
    expect(totals.gross).toBe(228);
    expect(totals.vat).toBe(28);
    expect(totals.net).toBe(200);
    expect(totals.qty).toBe(3);
  });
});

describe("pretul pornind de la cost", () => {
  it("ia costul mediu, apoi ultima intrare", () => {
    expect(unitCost({ avg_cost: "100.00", last_in_price: "90" })).toBe(100);
    expect(unitCost({ avg_cost: null, last_in_price: "90" })).toBe(90);
    expect(unitCost({ avg_cost: null })).toBeNull();
  });

  it("adauga profitul in procente sau in lei", () => {
    expect(priceFromCost(100, { percent: 15 })).toBe("115");
    expect(priceFromCost(100, { plus: 25.5 })).toBe("125.5");
    expect(priceFromCost(null, { percent: 15 })).toBeNull();
  });

  it("arata profitul randului inainte de inregistrare", () => {
    expect(lineProfit({ qty: "2", price: "150", vat_rate: "20" }, { avg_cost: "100" })).toBe(100);
    expect(lineProfit({ qty: "2", price: "150" }, {})).toBeNull();
  });
});

describe("ordinea randurilor", () => {
  it("muta randul si nu iese din lista", () => {
    expect(moveLine(["a", "b", "c"], 0, 1)).toEqual(["b", "a", "c"]);
    expect(moveLine(["a", "b", "c"], 0, -1)).toEqual(["a", "b", "c"]);
  });
});

describe("intrarea in valuta", () => {
  it("tine pretul in valuta si sumele in lei, la curs", () => {
    expect(lineSums({ qty: "2", price: "120", vat_rate: "20" }, 18)).toEqual({ gross: 4320, vat: 720, net: 3600, discount: 0, foreign: 240 });
    const totals = docTotals([{ qty: "2", price: "120", vat_rate: "20" }], "18");
    expect([totals.foreign, totals.gross]).toEqual([240, 4320]);
  });
});

describe("ferestrele de alegere", () => {
  const rows = [{ code: "PRO0054", name: "MB S1700 Gigabyte B760M" }, { code: "PRO0096", name: "Liquid Cooler CPU MSI" }, { code: "X1", name: "Răcitor" }];

  it("cauta toate cuvintele, in orice camp, fara diacritice", () => {
    expect(searchRows(rows, "msi cooler", ["code", "name"]).map((r) => r.code)).toEqual(["PRO0096"]);
    expect(searchRows(rows, "racitor", ["code", "name"]).map((r) => r.code)).toEqual(["X1"]);
    expect(searchRows(rows, "  ", ["code", "name"])).toHaveLength(3);
  });

  it("ia grupa cu toate subgrupele", () => {
    const groups = [{ id: 1, parent: null }, { id: 2, parent: 1 }, { id: 3, parent: 2 }, { id: 4, parent: null }];
    expect([...groupWithChildren(groups, 1)].sort()).toEqual([1, 2, 3]);
    expect(groupWithChildren(groups, null)).toBeNull();
  });

  it("produsul ales a doua oara creste cantitatea din cos", () => {
    const once = addToBasket([], { id: 7 }, "55");
    expect(once).toEqual([{ product: 7, qty: "1", price: "55" }]);
    expect(addToBasket(once, { id: 7 })).toEqual([{ product: 7, qty: "2", price: "55" }]);
  });

  it("propune contractul de banca", () => {
    expect(proposedContract([{ id: 1, kind: "cash", is_main: true }, { id: 2, kind: "bank" }]).id).toBe(2);
    expect(proposedContract([{ id: 1, kind: "cash" }]).id).toBe(1);
    expect(proposedContract([])).toBeNull();
  });
});

describe("tipul de curs de pe document", () => {
  const month = {
    dealers: [{ partner: 6, label: "Alfa", currencies: ["USD"] }],
    days: [{ date: "2026-11-13", rates: { USD: { bnm: "18.1762", maib_sell: "18.38", maib_buy: null, dealers: { 6: { rate: "18.31" } } } } }],
  };

  it("arata cursurile zilei, cu cele lipsa marcate", () => {
    const choices = rateChoices(month, "2026-11-13", "USD");
    expect(choices.find((c) => c.key === "bnm").rate).toBe(18.1762);
    expect(choices.find((c) => c.key === "maib_sell").rate).toBe(18.38);
    expect(choices.find((c) => c.key === "maib_buy").rate).toBeNull();
    expect(choices.find((c) => c.key === "dealer_6")).toEqual({ key: "dealer_6", label: "Curs Alfa", rate: 18.31 });
  });

  it("fara cursuri in acea zi toate lipsesc; dilerul altei valute nu apare", () => {
    const choices = rateChoices(month, "2026-11-14", "EUR");
    expect(choices.every((c) => c.rate === null)).toBe(true);
    expect(choices.some((c) => c.key === "dealer_6")).toBe(false);
  });
});

describe("grupa produsului si panoul de serii", () => {
  it("arata grupele cu drumul intreg, in ordine", () => {
    const groups = [{ id: 2, name: "Plăci de bază", parent: 1 }, { id: 1, name: "Componente", parent: null }, { id: 3, name: "Alimentare", parent: null }];
    expect(groupPaths(groups)).toEqual([{ id: 3, label: "Alimentare" }, { id: 1, label: "Componente" }, { id: 2, label: "Componente / Plăci de bază" }]);
  });

  it("tine panoul de serii intre limite", () => {
    expect(panelWidth(190, 200, 1400)).toBe(390);
    expect(panelWidth(190, -100, 1400)).toBe(170);
    expect(panelWidth(190, 5000, 1400)).toBe(980);
  });
});
