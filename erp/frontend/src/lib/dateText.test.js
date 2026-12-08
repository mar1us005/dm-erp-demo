import { describe, expect, it } from "vitest";
import { parseDay, shownDate } from "./dateText.js";

describe("data scrisă de om", () => {
  it("se arată ca zi.lună.an, oricare ar fi limba browserului", () => {
    expect(shownDate("2026-11-19")).toBe("19.11.2026");
    expect(shownDate("")).toBe("");
    expect(shownDate(null)).toBe("");
  });

  it("se citește în toate felurile în care se scrie", () => {
    expect(parseDay("19.11.2026")).toBe("2026-11-19");
    expect(parseDay("19/11/2026")).toBe("2026-11-19");
    expect(parseDay("1.2.26")).toBe("2026-02-01");
    expect(parseDay("19112026")).toBe("2026-11-19");
    expect(parseDay("191126")).toBe("2026-11-19");
    expect(parseDay(" 19 11 2026 ")).toBe("2026-11-19");
  });

  it("fără an ia anul dat", () => {
    expect(parseDay("5.3", 2026)).toBe("2026-03-05");
    expect(parseDay("0503", 2027)).toBe("2027-03-05");
  });

  it("o zi care nu există nu e primită", () => {
    expect(parseDay("31.02.2026")).toBe("");
    expect(parseDay("19.13.2026")).toBe("");
    expect(parseDay("abc")).toBe("");
    expect(parseDay("")).toBe("");
  });
});

describe("data afișată cu liniuță", () => {
  it("pune „—” când data lipsește și zi.lună.an când există", async () => {
    const { dayOrDash } = await import("./dateText.js");
    expect(dayOrDash("")).toBe("—");
    expect(dayOrDash(null)).toBe("—");
    expect(dayOrDash("2026-11-21T10:00:00")).toBe("21.11.2026");
  });
});
