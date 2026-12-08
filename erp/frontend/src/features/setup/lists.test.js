import { describe, expect, it } from "vitest";
import { contractsFor } from "../reconcile/Contracts.jsx";
import { withRates } from "./RefLists.jsx";

describe("nomenclatoarele de referinta", () => {
  it("valutele arata cursul BNM al zilei; leul e 1", () => {
    const rows = withRates([{ code: "MDL" }, { code: "USD" }, { code: "RON" }], { date: "2026-11-11", rates: { USD: "17.250000" } });
    expect(rows.map((row) => row.rate)).toEqual(["1", "17.250000", ""]);
    const from1c = withRates([{ code: "1", name: "Lei" }, { code: "2", name: "USD" }], { rates: { USD: "17.250000" } });
    expect(from1c.map((row) => row.rate)).toEqual(["1", "17.250000"]);
  });

  it("contractele se filtreaza pe active, cu termen aproape sau depasit, si inchise", () => {
    const today = new Date("2026-11-11T12:00:00");
    const contracts = [
      { id: 1, closed: false, ends: "2026-11-20" },
      { id: 2, closed: false, ends: "2026-10-01" },
      { id: 3, closed: false, ends: "2027-06-01" },
      { id: 4, closed: true, ends: "2026-10-01" },
    ];
    const ids = (filter) => contractsFor(contracts, filter, today).map((c) => c.id);
    expect(ids("open")).toEqual([1, 2, 3]);
    expect(ids("soon")).toEqual([1, 2]);
    expect(ids("closed")).toEqual([4]);
    expect(ids("all")).toEqual([1, 2, 3, 4]);
  });
});
