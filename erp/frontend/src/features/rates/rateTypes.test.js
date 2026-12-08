import { describe, expect, it } from "vitest";
import { defaultRateType, moveRow, rateLabel, rateOf, rateOptions } from "./rateTypes.js";

const table = {
  types: [{ key: "bnm", name: "BNM (oficial)", short: "BNM" }, { key: "maib_sell", name: "maib vinde", short: "maib V" },
    { key: "deghest_buy", name: "Deghest cumpără", short: "Degh C" }, { key: "manual", name: "Scris de mână", short: "man." }],
  rates: { USD: { bnm: "17.5000", maib_sell: "17.8000" }, EUR: {} },
  rules: [{ doc_type: "", contract: "", rate_type: "bnm" }, { doc_type: "invoice", contract: "", rate_type: "maib_sell" },
    { doc_type: "invoice", contract: "cash", rate_type: "deghest_buy" }],
  dealers: [7],
};

describe("tipurile de curs pe document", () => {
  it("ia cursul tipului pentru valuta documentului", () => {
    expect(rateOf(table, "maib_sell", "USD")).toBe(17.8);
    expect(rateOf(table, "deghest_buy", "USD")).toBeNull();
    expect(rateOf(null, "bnm", "USD")).toBeNull();
  });

  it("alege regula cea mai apropiata de document si contract", () => {
    expect(defaultRateType(table, "receipt")).toBe("bnm");
    expect(defaultRateType(table, "invoice", 3, "bank")).toBe("maib_sell");
    expect(defaultRateType(table, "invoice", 3, "cash")).toBe("deghest_buy");
  });

  it("documentele dilerului iau cursul lui", () => {
    expect(defaultRateType(table, "receipt", 7)).toBe("dealer_7");
    expect(defaultRateType(table, "receipt", "7")).toBe("dealer_7");
  });

  it("preturile in valuta raman la maib vinde pana au regula lor", () => {
    expect(defaultRateType(table, "price", 7)).toBe("maib_sell");
    const own = { ...table, rules: [...table.rules, { doc_type: "price", contract: "", rate_type: "bnm" }] };
    expect(defaultRateType(own, "price")).toBe("bnm");
  });

  it("arata cursul zilei in lista si spune cand lipseste", () => {
    const rows = rateOptions(table, "USD", "maib_sell");
    expect(rows.map(rateLabel)).toEqual(["BNM (oficial) · 17,5000", "maib vinde · 17,8000", "Deghest cumpără · fără curs", "Scris de mână"]);
    expect(rateOptions(table, "USD", "dealer_9")[0].key).toBe("dealer_9");
  });

  it("muta un rand fara sa iasa din lista", () => {
    expect(moveRow([1, 2, 3], 0, 1)).toEqual([2, 1, 3]);
    expect(moveRow([1, 2, 3], 0, -1)).toEqual([1, 2, 3]);
  });
});
