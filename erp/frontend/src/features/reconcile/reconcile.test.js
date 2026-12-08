import { describe, expect, it } from "vitest";
import { linesFor } from "./AgentReconcile.jsx";
import { contractWarning } from "./PartnerContracts.jsx";

describe("contractWarning", () => {
  const today = new Date("2026-11-10T10:00:00");
  it("spune cand contractul a expirat sau expira curand", () => {
    expect(contractWarning({ ends: "2026-11-01" }, today)).toBe("expirat");
    expect(contractWarning({ ends: "2026-11-25" }, today)).toBe("expiră în 15 zile");
    expect(contractWarning({ ends: "2027-03-01" }, today)).toBe("");
  });
  it("tace la contractele fara termen sau inchise", () => {
    expect(contractWarning({ ends: null }, today)).toBe("");
    expect(contractWarning({ ends: "2026-11-01", closed: true }, today)).toBe("");
  });
});

describe("linesFor", () => {
  const lines = [{ state: "matched" }, { state: "accepted" }, { state: "check" }, { state: "ignored" }, { state: "agent_only" }];
  it("pune liniile acceptate de mana la potrivite", () => {
    expect(linesFor(lines, "matched")).toHaveLength(2);
    expect(linesFor(lines, "check")).toEqual([{ state: "check" }]);
    expect(linesFor(lines, "agent_only")).toHaveLength(1);
  });
});
