import { describe, expect, it } from "vitest";
import { bankLabel, branchOf, ibanBank, matchBanks } from "./banks.js";

const banks = [
  { id: 1, name: "BANCA DE ECONOMII SA Chisinau", bic: "BECOMDZX", code_1c: "280101601", corr_account: "35215601", address: "" },
  { id: 2, name: "Banca de Economii SA f.N11 Donduseni", bic: "BECOMDZX", branch: "BECOMDZX611", code_1c: "280101611", corr_account: "35215601", address: "or. Dondușeni", swift: "BECOMD2X", acc: "33114001" },
  { id: 3, name: "BC Moldova Agroindbank SA", bic: "AGRNMD2X", code_1c: "280101710", corr_account: "", address: "Chișinău" },
];

describe("alegerea bancii", () => {
  it("cauta in toate coloanele, fara diacritice, cu toate cuvintele", () => {
    expect(matchBanks(banks, "").map((b) => b.id)).toEqual([1, 2, 3]);
    expect(matchBanks(banks, "donduseni").map((b) => b.id)).toEqual([2]);
    expect(matchBanks(banks, "economii 611").map((b) => b.id)).toEqual([2]);
    expect(matchBanks(banks, "280101710").map((b) => b.id)).toEqual([3]);
    expect(matchBanks(banks, "35215601").map((b) => b.id)).toEqual([1, 2]);
    expect(matchBanks(banks, "chisinau").map((b) => b.id)).toEqual([1, 3]);
    expect(matchBanks(banks, "xyz")).toEqual([]);
  });

  it("cauta si dupa SWIFT si ACC, iar prima coloana e BRANCH-ul", () => {
    expect(matchBanks(banks, "33114001").map((b) => b.id)).toEqual([2]);
    expect(matchBanks(banks, "becomd2x").map((b) => b.id)).toEqual([2]);
    expect(branchOf(banks[1])).toBe("BECOMDZX611");
    expect(branchOf(banks[0])).toBe("BECOMDZX");
  });

  it("bancile al caror BRANCH incepe cu textul vin primele", () => {
    expect(matchBanks(banks, "ag").map((b) => b.id)).toEqual([3]);
    expect(matchBanks(banks, "be").map((b) => b.id)).toEqual([1, 2]);
  });

  it("propune cautarea dupa banca din IBAN", () => {
    expect(ibanBank("MD24AG000900000000000006")).toBe("AG");
    expect(ibanBank("md24 be00 0000")).toBe("BE");
    expect(ibanBank("22510001")).toBe("");
    expect(ibanBank("")).toBe("");
  });

  it("arata banca aleasa cu numele si BIC-ul", () => {
    expect(bankLabel(banks[2])).toBe("BC Moldova Agroindbank SA · AGRNMD2X");
    expect(bankLabel({ name: "Fara BIC", bic: "" })).toBe("Fara BIC");
    expect(bankLabel(null)).toBe("");
  });
});
