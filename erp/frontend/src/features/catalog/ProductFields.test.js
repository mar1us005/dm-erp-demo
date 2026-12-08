import { describe, expect, it } from "vitest";
import { productDefaults } from "./ProductFields.jsx";

describe("productDefaults", () => {
  it("alege buc, TVA cu codul 1 si Lei, ca in 1C", () => {
    const lists = {
      units: [{ id: 1, name: "kg" }, { id: 2, name: "buc" }],
      vatRates: [{ id: 5, code: "3", name: "8%" }, { id: 6, code: "1", name: "20%" }],
      currencies: [{ id: 9, name: "USD" }, { id: 10, name: "Lei" }],
    };
    expect(productDefaults(lists)).toEqual({ unit: "buc", vat: 6, currency: 10 });
  });

  it("fara liste din 1C pastreaza buc si lasa TVA si valuta goale", () => {
    expect(productDefaults({ units: [], vatRates: [], currencies: [] })).toEqual({ unit: "buc", vat: null, currency: null });
  });
});
