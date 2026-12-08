import { describe, expect, it } from "vitest";
import { state, waitingCards } from "./ServiceStatus.jsx";

describe("Stare și sarcini", () => {
  it("o sarcină rămasă în urmă e „Întârziată”, nu „A mers”", () => {
    expect(state({ ok: true, late: true })).toBe("Întârziată");
    expect(state({ ok: false, late: true })).toBe("A eșuat");
    expect(state({ ok: true })).toBe("A mers");
    expect(state({ ok: null })).toBe("—");
  });

  it("cartonașul sarcinilor duce la tabelul lor", () => {
    expect(waitingCards({ tasks_failed: 2 })).toEqual([{ key: "tasks_failed", title: "Sarcini eșuate sau întârziate", action: "tasks", count: 2 }]);
  });
});
