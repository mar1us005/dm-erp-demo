import { describe, expect, it } from "vitest";
import { byProgress, countedText, groupText, photoSize, progressText, wantsScanFocus } from "./countRules.js";

describe("ecranul de numarare", () => {
  it("spune progresul pe scurt", () => {
    expect(progressText({ products: 0 })).toBe("nimic numărat încă");
    expect(progressText({ products: 40, done: 12, serials: 318 })).toBe("12 din 40 produse finalizate · 318 serii");
    expect(progressText({ products: 1, done: 1, serials: 1 })).toBe("1 din 1 produs finalizat · 1 serie");
  });

  it("micsoreaza fotografia pastrand proportia", () => {
    expect(photoSize(4000, 3000)).toEqual({ width: 1600, height: 1200 });
    expect(photoSize(800, 600)).toEqual({ width: 800, height: 600 });
  });

  it("arata cantitatea numarata", () => {
    expect(countedText({ tracks_serials: true, qty: "3" })).toBe("3 serii");
    expect(countedText({ tracks_serials: false, qty: "12.5", unit: "m" })).toBe("12,5 m");
  });

  it("pune produsele in lucru inaintea celor finalizate", () => {
    const rows = [{ name: "B", status: "done" }, { name: "C", status: "counting" }, { name: "A", status: "done" }];
    expect(byProgress(rows).map((r) => r.name)).toEqual(["C", "A", "B"]);
  });

  it("spune cat s-a numarat dintr-o grupa", () => {
    expect(groupText({ products: 0, counted: 0 })).toBe("fără produse");
    expect(groupText({ products: 1, counted: 0 })).toBe("1 produs");
    expect(groupText({ products: 40, counted: 0 })).toBe("40 produse");
    expect(groupText({ products: 40, counted: 3 })).toBe("3 din 40 numărate");
  });

  it("trimite scanarea in campul de scanare cand nu e activ niciun camp", () => {
    expect(wantsScanFocus({ key: "A" }, { tagName: "BODY" })).toBe(true);
    expect(wantsScanFocus({ key: "5" }, { tagName: "BUTTON" })).toBe(true);
    expect(wantsScanFocus({ key: "Unidentified" }, null)).toBe(true);
    // Ce se scrie intr-un camp ramane acolo; scurtaturile si tastele de comanda nu se ating.
    expect(wantsScanFocus({ key: "A" }, { tagName: "INPUT" })).toBe(false);
    expect(wantsScanFocus({ key: "A" }, { tagName: "DIV", isContentEditable: true })).toBe(false);
    expect(wantsScanFocus({ key: "c", ctrlKey: true }, { tagName: "BODY" })).toBe(false);
    expect(wantsScanFocus({ key: "Enter" }, { tagName: "BUTTON" })).toBe(false);
    expect(wantsScanFocus({ key: "Tab" }, { tagName: "BODY" })).toBe(false);
  });
});
