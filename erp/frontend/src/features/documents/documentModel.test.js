import { describe, expect, it } from "vitest";
import { accountCurrencies, lineBody, plain, text } from "./documentModel.js";

describe("modelul documentului", () => {
  it("contul fără valute e în lei", () => {
    expect(accountCurrencies({})).toEqual(["MDL"]);
    expect(accountCurrencies({ currencies: ["USD", "EUR"] })).toEqual(["USD", "EUR"]);
  });

  it("rândul pleacă la server cu câmpurile goale ca „fără valoare”", () => {
    const body = lineBody({ product: 3, qty: "2", serials: "a1 b2", costs: {}, discount: "", places: "", warranty_months: "", expiry_date: "", new_sale_price: "", book_qty: "" });
    expect(body.serials).toEqual(["A1", "B2"]);
    expect(body).toMatchObject({ discount: "0", places: null, warranty_months: null, expiry_date: null, new_sale_price: null, book_qty: null, note: "" });
    expect(body).not.toHaveProperty("costs");
  });

  it("scrie valorile pentru câmpuri", () => {
    expect(text(null)).toBe("");
    expect(plain("12.50")).toBe("12.5");
    expect(plain("")).toBe("");
  });
});
