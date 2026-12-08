import { describe, expect, it } from "vitest";
import { cleanSerial, parseSerials, sameStyle } from "./format.js";

describe("regulile seriilor", () => {
  it("scrie seria fara spatii si cu litere mari", () => {
    expect(cleanSerial("  sn 12-ab ")).toBe("SN12-AB");
    expect(cleanSerial(null)).toBe("");
  });

  it("desparte seriile scrise una dupa alta si le aduce la aceeasi forma", () => {
    expect(parseSerials("sn1\nSn2, sn3;  \n")).toEqual(["SN1", "SN2", "SN3"]);
  });

  it("recunoaste seriile de aceeasi forma: aceeasi lungime, semnele in aceleasi locuri", () => {
    expect(sameStyle("SN12-AB", "xy34-cd")).toBe(true);
    expect(sameStyle("5CD123X7", "5CD12AB3")).toBe(true);
    expect(sameStyle("SN12-AB", "SN12-ABC")).toBe(false);
    expect(sameStyle("SN12-AB", "SN1-2AB")).toBe(false);
  });
});
