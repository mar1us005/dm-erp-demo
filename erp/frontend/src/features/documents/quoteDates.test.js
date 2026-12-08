import { describe, expect, it } from "vitest";
import { plusDays } from "./DocumentWindow.jsx";

describe("contul de plată nou", () => {
  it("e valabil trei zile de la data lui", () => {
    expect(plusDays("2026-11-09", 3)).toBe("2026-11-12");
    expect(plusDays("2026-12-30", 3)).toBe("2027-01-02");
    expect(plusDays("", 3)).toBe("");
  });
});
