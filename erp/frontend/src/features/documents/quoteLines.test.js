import { describe, expect, it } from "vitest";
import { fillMarket, missingStock, percentOf, priceSource, quoteLine, quoteRow, refreshMarket, sortLines, specialFrom } from "./quoteLines.js";

const market = { 7: { price: "2889.00", source: "market", site_title: "Ultra" }, 8: { price: "2949.00", source: "floor", site_title: "Ultra" } };

describe("oferta: pret, reducere, pret special", () => {
  it("socoteste pretul special si reducerea in ambele sensuri", () => {
    expect(specialFrom("2899", "10")).toBe("2609.1");
    expect(percentOf("2899", "2500")).toBe("13.76");
    expect(percentOf("2899", "2899")).toBe("");
    expect(percentOf("", "100")).toBe("");
  });

  it("oferta veche cu reducere pe rand trece pe pretul special, cu aceeasi suma", () => {
    expect(quoteLine({ price: "100", discount: "10", list_price: "" })).toMatchObject({ list_price: "100", price: "90", discount: "" });
    expect(quoteLine({ price: "100", discount: "", list_price: "" })).toMatchObject({ list_price: "100", price: "100" });
    expect(quoteLine({ price: "90", discount: "", list_price: "100" }).list_price).toBe("100");
  });

  it("randurile noi iau pretul din piata, celelalte raman", () => {
    const lines = fillMarket([
      { product: 7, price: "3000", list_price: "" },
      { product: 9, price: "150", list_price: "" },
      { product: 8, price: "2500", list_price: "2600" },
    ], market);
    expect(lines[0]).toMatchObject({ list_price: "2889", price: "2889" });
    expect(lines[1]).toMatchObject({ list_price: "150", price: "150" });
    expect(lines[2]).toMatchObject({ list_price: "2600", price: "2500" });
  });

  it("pretul din piata se trece in valuta documentului", () => {
    expect(fillMarket([{ product: 7, price: "0", list_price: "" }], market, 20)[0].price).toBe("144.45");
  });

  it("recalcularea pastreaza reducerea fiecarui rand", () => {
    const { lines, changed } = refreshMarket([{ product: 7, list_price: "3000", price: "2700" }, { product: 9, list_price: "10", price: "10" }], market);
    expect(changed).toBe(1);
    expect(lines[0]).toMatchObject({ list_price: "2889", price: "2600.1" });
  });

  it("eticheta spune de unde vine pretul", () => {
    expect(priceSource({ list_price: "2889" }, market[7]).text).toBe("piață: Ultra");
    expect(priceSource({ list_price: "2949" }, market[8]).floor).toBe(true);
    expect(priceSource({ list_price: "3000" }, market[7])).toBeNull();
    expect(priceSource({ list_price: "2889" }, { price: "2889.00", site_title: "Ultra" }).text).toBe("propus din piață");
  });
});

describe("oferta: coloanele Stoc si Cost, sortarea", () => {
  it("socoteste costul, castigul si stocul din depozitul ofertei", () => {
    const row = quoteRow({ qty: "2", price: "300", list_price: "350" }, { code: "P1", name: "Mouse" }, {
      sum: 600, here: "Magazin", extra: { avg_cost: "200", stock: "5", stock_by_warehouse: [{ warehouse: "Magazin", qty: "3.000" }] },
    });
    expect(row).toMatchObject({ code: "P1", cost: 200, profit: 200, margin: 50, stock: 5, here: 3, pct: 14.29 });
  });

  it("fara cost nu inventeaza castig", () => {
    expect(quoteRow({ qty: "1", price: "10" }, null, { sum: 10 })).toMatchObject({ cost: null, profit: null, here: null });
  });

  it("ordoneaza dupa numere sau text, cu golurile la sfarsit", () => {
    const lines = [{ id: "a" }, { id: "b" }, { id: "c" }];
    const rows = [{ sum: 5, name: "Șină" }, { sum: null, name: "Ac" }, { sum: 9, name: "Bec" }];
    expect(sortLines(lines, rows, "sum").map((l) => l.id)).toEqual(["a", "c", "b"]);
    expect(sortLines(lines, rows, "sum", "desc").map((l) => l.id)).toEqual(["c", "a", "b"]);
    expect(sortLines(lines, rows, "name").map((l) => l.id)).toEqual(["b", "c", "a"]);
  });
});

describe("factura din oferta verifica stocul", () => {
  it("aduna randurile aceluiasi produs si sare serviciile", () => {
    const stock = [
      { id: 1, name: "Mouse", stock_by_warehouse: [{ warehouse: "Magazin", qty: "3.000" }] },
      { id: 2, name: "Montaj", kind: "service" },
      { id: 3, name: "Monitor", stock_by_warehouse: [{ warehouse: "Depozit", qty: "9" }] },
    ];
    const lines = [{ product: 1, qty: "2" }, { product: 1, qty: "2" }, { product: 2, qty: "1" }, { product: 3, qty: "1" }];
    expect(missingStock(lines, stock, "Magazin")).toEqual([{ name: "Mouse", need: 4, have: 3 }, { name: "Monitor", need: 1, have: 0 }]);
  });
});
