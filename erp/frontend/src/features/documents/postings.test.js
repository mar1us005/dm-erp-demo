import { describe, expect, it } from "vitest";
import { groupEntries } from "./postings.js";

describe("groupEntries", () => {
  it("aduna randurile pe perechea debit / credit", () => {
    const rows = [
      { debit: "221.1", credit: "611.2", amount: 100.1, qty: 0 },
      { debit: "221.1", credit: "611.2", amount: 99.9, qty: 0 },
      { debit: "711.2", credit: "217.1", amount: 85.71, qty: 1 },
      { debit: "711.2", credit: "217.1", amount: "14.29", qty: 2.5 },
    ];
    expect(groupEntries(rows)).toEqual([
      { debit: "221.1", credit: "611.2", amount: 200, qty: 0 },
      { debit: "711.2", credit: "217.1", amount: 100, qty: 3.5 },
    ]);
  });
  it("fara randuri da lista goala", () => expect(groupEntries(null)).toEqual([]));
});
