import { describe, expect, it } from "vitest";
import { changed, gridPrice, leiPrice, priceCurrency } from "./prices.js";

describe("gridPrice", () => {
  const product = { id: 7, sale_price: "1000.00" };
  it("fara grila ia pretul Retail", () => expect(gridPrice(product, null)).toBe("1000"));
  it("scade reducerea grilei", () => expect(gridPrice(product, { discount: "5", is_default: false, prices: {} })).toBe("950"));
  it("pretul fixat pe grila castiga", () => expect(gridPrice(product, { discount: "5", is_default: false, prices: { 7: "920.00" } })).toBe("920"));
});

describe("changed", () => {
  it("salveaza doar schimbarile reale", () => {
    expect(changed("950", "950", null, false)).toBe(false);
    expect(changed("940", "950", null, false)).toBe(true);
    expect(changed("", "950", "950", false)).toBe(true);
    expect(changed("", "1000", "1000", true)).toBe(false);
  });
});

describe("pretul scris in valuta", () => {
  const currencies = [{ id: 1, code: "498", name: "Lei" }, { id: 2, code: "840", name: "USD" }, { id: 3, code: "EUR", name: "Euro" }];

  it("gaseste valuta pretului dupa codul sau denumirea din 1C; leul nu e valuta", () => {
    expect(priceCurrency({ currency: 2 }, currencies)).toBe("USD");
    expect(priceCurrency({ currency: 3 }, currencies)).toBe("EUR");
    expect(priceCurrency({ currency: 1 }, currencies)).toBe("");
    expect(priceCurrency({ currency: null }, currencies)).toBe("");
    expect(priceCurrency(undefined, currencies)).toBe("");
  });

  it("trece pretul in lei la cursul zilei; fara curs il lasa si spune ca lipseste", () => {
    expect(leiPrice("100", "USD", { USD: "18.38" })).toEqual({ price: "1838", rate: 18.38 });
    expect(leiPrice("9.99", "USD", { USD: "18.38" })).toEqual({ price: "183.62", rate: 18.38 });
    expect(leiPrice("100", "", { USD: "18.38" })).toEqual({ price: "100", rate: null });
    expect(leiPrice("100", "USD", {})).toEqual({ price: "100", rate: null, missing: true });
  });
});

import { markup } from "./prices.js";

describe("adaosul fata de cost", () => {
  it("se arata in procente intregi", () => {
    expect(markup("9000", "8400")).toBe(7);
    expect(markup("2500", "6600")).toBe(-62);
  });
  it("lipseste fara cost sau cand pretul e in valuta", () => {
    expect(markup("250", null)).toBeNull();
    expect(markup("250", "120", "USD")).toBeNull();
  });
});
