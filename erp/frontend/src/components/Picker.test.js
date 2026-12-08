import { describe, expect, it } from "vitest";
import { matchOptions } from "./Picker.jsx";

const options = [
  { value: 1, label: "PRO.000098 D-Link Wireless Acces Point" },
  { value: 2, label: "PRO.000682 Accesorii Cart. OPC SCC" },
  { value: 3, label: "PRO.002948 Notebook ASUS ROG Strix G16" },
  { value: 4, label: "ACCES GRUP SRL", hint: "1009900000055" },
];

describe("matchOptions", () => {
  it("gaseste dupa cod sau parti din denumire, in orice ordine", () => {
    expect(matchOptions(options, "rog asus").map((o) => o.value)).toEqual([3]);
    expect(matchOptions(options, "002948").map((o) => o.value)).toEqual([3]);
  });

  it("cauta si in codul fiscal si ignora diacriticele", () => {
    expect(matchOptions(options, "1009900").map((o) => o.value)).toEqual([4]);
    expect(matchOptions([{ value: 9, label: "Chișinău" }], "chisinau")).toHaveLength(1);
  });

  it("pune primele potrivirile care incep cu textul", () => {
    expect(matchOptions(options, "acce").map((o) => o.value)).toEqual([4, 1, 2]);
  });

  it("limiteaza lista", () => {
    const many = Array.from({ length: 100 }, (_, i) => ({ value: i, label: `Produs ${i}` }));
    expect(matchOptions(many, "produs", 40)).toHaveLength(40);
  });
});
