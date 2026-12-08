import { describe, expect, it } from "vitest";
import { balanceText, currenciesFor } from "./MoneySetup.jsx";

describe("conturi si case", () => {
  it("contul bancar pastreaza o singura valuta, casa pe toate", () => {
    expect(currenciesFor("bank", ["USD", "EUR"])).toEqual(["USD"]);
    expect(currenciesFor("cash", ["MDL", "USD", "EUR"])).toEqual(["MDL", "USD", "EUR"]);
    expect(currenciesFor("cash", [])).toEqual(["MDL"]);
  });
  it("soldul se scrie pe fiecare valuta", () => {
    expect(balanceText({ balances: { MDL: "12300", USD: "450" } })).toMatch(/MDL · .*USD/);
    expect(balanceText({ balance: "10" })).toMatch(/MDL/);
  });
});
