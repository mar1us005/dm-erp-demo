import { describe, expect, it } from "vitest";
import { DEFAULT_KEYS, actionFor, cleanKeys, comboOf, keyLabel, setKeys, usable } from "./keys.js";
import { comboProblem } from "../features/admin/KeySettings.jsx";

describe("combinatiile de taste", () => {
  it("scrie combinatia apasata la fel ca in setari", () => {
    expect(comboOf({ key: "H", code: "KeyH", altKey: true })).toBe("alt+h");
    expect(comboOf({ key: "Ș", code: "KeyS", ctrlKey: true, shiftKey: true })).toBe("ctrl+shift+s");
    expect(comboOf({ key: "F8", code: "F8" })).toBe("f8");
    expect(comboOf({ key: "Control", code: "ControlLeft", ctrlKey: true })).toBe("");
  });
  it("nu accepta tastele browserului sau litere fara Ctrl/Alt", () => {
    expect(usable("ctrl+c")).toBe(false);
    expect(usable("h")).toBe(false);
    expect(usable("f8")).toBe(true);
    expect(usable("ctrl+alt+p")).toBe(true);
  });
  it("aceeasi combinatie ramane la o singura actiune", () => {
    const keys = cleanKeys({ products: "alt+x", partners: "alt+x" });
    expect(keys.products).toBe("alt+x");
    expect(keys.partners).toBe(DEFAULT_KEYS.partners);
  });
  it("gaseste actiunea si arata eticheta", () => {
    setKeys({ ...DEFAULT_KEYS, cashIn: "ctrl+shift+i" });
    expect(actionFor("ctrl+shift+i")).toBe("cashIn");
    expect(keyLabel("cashIn")).toBe("Ctrl+Shift+I");
    expect(keyLabel("products")).toBe("Alt+H");
    setKeys(DEFAULT_KEYS);
  });
  it("spune de ce o combinatie nu merge", () => {
    expect(comboProblem(DEFAULT_KEYS, "cashIn", "alt+h")).toMatch(/Produse/);
    expect(comboProblem(DEFAULT_KEYS, "cashIn", "ctrl+v")).toMatch(/browserului/);
    expect(comboProblem(DEFAULT_KEYS, "cashIn", "ctrl+alt+i")).toBe("");
  });
});
