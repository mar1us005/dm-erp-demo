import { describe, expect, it } from "vitest";
import { changedFields } from "./CompanySettings.jsx";

describe("changedFields", () => {
  const before = { name: "DEMOTRADE SRL", fiscal_code: "1000000000099", vat_code: "", address: "Chișinău", phone: "", logo: "", print_account: "" };
  it("arata doar campurile schimbate, fara spatiile de la capete", () => {
    expect(changedFields(before, { ...before, address: " Chișinău " })).toEqual([]);
    expect(changedFields(before, { ...before, vat_code: "0201234" })).toEqual([["Cod TVA", "", "0201234"]]);
  });
  it("logo-ul apare doar ca imagine schimbata", () => {
    expect(changedFields(before, { ...before, logo: "data:image/png;base64,AAA" })).toEqual([["Logo", "", "imagine nouă"]]);
  });
});
