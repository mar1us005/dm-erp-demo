import { describe, expect, it } from "vitest";
import { startOfYear } from "./ProductMovement.jsx";

describe("startOfYear", () => {
  it("propune perioada de la 1 ianuarie", () => {
    expect(startOfYear("2026-11-10")).toBe("2026-01-01");
  });
});
