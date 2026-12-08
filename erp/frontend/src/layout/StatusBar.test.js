import { describe, expect, it } from "vitest";
import { period, syncLabel } from "./StatusBar.jsx";

describe("bara de stare", () => {
  it("arata trimestrul ca in TN", () => {
    expect(period(new Date(2026, 10, 9))).toBe("trimestrul IV 2026");
    expect(period(new Date(2026, 0, 1))).toBe("trimestrul I 2026");
  });

  it("descrie legatura cu 1C", () => {
    expect(syncLabel({ running: true })).toEqual({ tone: "busy", text: "1C: se sincronizează…" });
    expect(syncLabel({ job: { state: "error" } }).tone).toBe("error");
    expect(syncLabel({ job: null, pending: 0, errors: 0 }).text).toBe("1C: nesincronizat încă");
    expect(syncLabel({ job: { state: "done", finished_at: "2026-11-09T09:42:00Z" }, pending: 2, errors: 1 }).text).toMatch(/^1C: 3 în așteptare/);
  });
});
