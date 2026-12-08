import { describe, expect, it } from "vitest";
import { pdfName } from "./PrintPreview.jsx";

describe("numele PDF-ului tipărit", () => {
  it("are tipul, numărul și clientul, fără caractere interzise", () => {
    expect(pdfName("Oferta OFR-000001 Client Demo SRL")).toBe("Oferta OFR-000001 Client Demo SRL");
    expect(pdfName('Cont de plata CP-1 „DELTA” SRL / filiala: "Nord"')).toBe("Cont de plata CP-1 „DELTA” SRL filiala Nord");
    expect(pdfName(undefined)).toBe("");
  });
});
