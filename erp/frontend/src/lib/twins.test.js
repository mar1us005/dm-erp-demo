import { describe, expect, it } from "vitest";
import { sameName, twins } from "./twins.js";

describe("dubluri după denumire", () => {
  it("aceeași denumire, scrisă altfel, e aceeași", () => {
    expect(sameName("BETA GRUP SRL", 'S.C. "Beta Grup" S.R.L.')).toBe(true);
    expect(sameName("Router UDR7", "router  udr7 ")).toBe(true);
    expect(sameName("Router UDR7", "Router UDR6")).toBe(false);
    expect(sameName("", "")).toBe(false);
  });

  it("găsește celelalte rânduri cu aceeași denumire, fără rândul însuși", () => {
    const rows = [{ id: 1, name: "Furnizor Demo SRL" }, { id: 2, name: "FURNIZOR DEMO S.R.L." }, { id: 3, name: "Alt agent" }];
    expect(twins("Furnizor Demo SRL", rows, (row) => row.id === 1).map((row) => row.id)).toEqual([2]);
    expect(twins("Fu", rows)).toEqual([]);
  });
});
