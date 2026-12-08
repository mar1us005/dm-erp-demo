import { describe, expect, it } from "vitest";
import { DAILY, splitDocuments } from "./QuickBar.jsx";

describe("bara rapidă", () => {
  it("lasă la vedere doar documentele de zi cu zi; restul merg sub „Alte documente”", () => {
    const { shown, more } = splitDocuments(() => true);
    expect(shown.map(([code]) => code)).toEqual(["receipt", "invoice", "cash_in", "cash_out"]);
    expect(more.map(([code]) => code)).toEqual(["offer", "proforma", "reservation", "assembly", "disassembly", "inventory", "transfer"]);
    expect(DAILY).toHaveLength(4);
  });

  it("arată doar ce poate crea rolul", () => {
    const { shown, more } = splitDocuments((code) => code === "invoice" || code === "offer");
    expect(shown.map(([code]) => code)).toEqual(["invoice"]);
    expect(more.map(([code]) => code)).toEqual(["offer"]);
  });
});
