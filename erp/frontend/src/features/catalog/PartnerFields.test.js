import { describe, expect, it } from "vitest";
import { kindFromCode, makeMain, nextAccountName } from "./PartnerFields.jsx";

describe("fisa partenerului ca in 1C", () => {
  it("deduce tipul din codul fiscal", () => {
    expect(kindFromCode("2001234567890")).toBe("person");
    expect(kindFromCode("1009900000055")).toBe("organization");
    expect(kindFromCode("")).toBe("organization");
  });

  it("numeste contul nou ca in 1C", () => {
    expect(nextAccountName("ALFA GRUP SRL", [{}])).toBe("ALFA GRUP SRL 2");
  });

  it("pastreaza un singur cont principal", () => {
    expect(makeMain([{ main: true }, { main: false }], 1).map((a) => a.main)).toEqual([false, true]);
  });
});
