import { describe, expect, it } from "vitest";
import { isBest, rateText } from "./rates.js";

describe("ecranul de cursuri", () => {
  it("scrie cursul cu virgula si liniuta cand lipseste", () => {
    expect(rateText("20.07")).toBe("20,07");
    expect(rateText("20.1574", 4)).toBe("20,1574");
    expect(rateText(null)).toBe("—");
    expect(rateText("")).toBe("—");
  });

  it("marcheaza cea mai buna valoare a zilei", () => {
    expect(isBest("20.11", "20.11")).toBe(true);
    expect(isBest("20.10", "20.11")).toBe(false);
    expect(isBest(null, "20.11")).toBe(false);
    expect(isBest("20.11", null)).toBe(false);
  });
});
