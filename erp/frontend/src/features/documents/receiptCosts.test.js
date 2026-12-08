import { describe, expect, it } from "vitest";
import { COST_KINDS, costRows, costsTotal, spread } from "./receiptCosts.js";

describe("cheltuielile pe intrare", () => {
  it("adună sumele rândurilor", () => {
    expect(costsTotal({ costs: [{ amount: "50" }, { amount: "25.5" }, { amount: "" }] })).toBe(75.5);
    expect(costsTotal({})).toBe(0);
  });

  it("împarte ca 1C: după valoare, ultimul rând ia restul", () => {
    expect(spread(10, [100, 100, 100])).toEqual([3.33, 3.33, 3.34]);
    expect(spread(40, [300, 100])).toEqual([30, 10]);
  });

  it("fără valori împarte în părți egale", () => {
    expect(spread(9, [0, 0, 0])).toEqual([3, 3, 3]);
    expect(spread(5, [])).toEqual([]);
  });

  it("are transport, vamă și alte cheltuieli", () => {
    expect(COST_KINDS.map(([code]) => code)).toEqual(["transport", "customs", "other"]);
  });

  it("rândurile lipsă pornesc goale", () => {
    expect(costRows({})).toEqual([]);
    expect(costRows({ costs: [{ kind: "transport", partner: 3, amount: "5" }] })).toHaveLength(1);
  });
});
