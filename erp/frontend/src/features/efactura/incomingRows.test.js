import { describe, expect, it } from "vitest";
import { attentionFirst, cleanName, handled, incomingRows, receiptState, productFromLine, receiptMapping, searchHint, serviceFromLine, sharedParts, tallyText } from "./incomingRows.js";

describe("factura rezolvată", () => {
  it("are intrare de marfă sau e cheltuială pe o intrare", () => {
    expect(handled({ receipt: 3 })).toBe(3);
    expect(handled({ receipt: null, cost_of: 9 })).toBe(9);
    expect(handled({ receipt: null, cost_of: null })).toBe(null);
  });

  it("spune în coloană ce e cu factura", () => {
    expect(receiptState({ receipt: 1 })).toBe("Creată");
    expect(receiptState({ cost_of: 2 })).toBe("Cheltuială pe intrare");
    expect(receiptState({ cost_hint: "customs" })).toBe("Pare cheltuială: vamă");
    expect(receiptState({})).toBe("De creat");
  });
});

const lines = [{ id: 1, name: "Lenovo IP Slim 3" }, { id: 2, name: "Dell P2425H" }, { id: 3, name: "Scaun" }];
const match = { lines: [
  { line: 1, product: 10, state: "known", reason: "același articol de la acest furnizor" },
  { line: 2, product: 20, state: "proposed", reason: "denumire asemănătoare" },
  { line: 3, product: null, state: "none", reason: "" },
] };

describe("randurile facturii primite", () => {
  it("arata ce e recunoscut, ce e propus si ce e de ales", () => {
    const rows = incomingRows(lines, match, {}, new Set());
    expect(rows.map((row) => [row.state, row.product])).toEqual([["known", 10], ["proposed", 20], ["none", null]]);
    expect(rows[2]).toMatchObject({ candidates: [], draft: null });
    expect(tallyText(rows)).toBe("1 recunoscut · 1 propus, de confirmat · 1 de ales");
    expect(receiptMapping(rows)).toBeNull();
  });

  it("propunerea confirmata si produsul ales de om fac randul gata", () => {
    const rows = incomingRows(lines, match, { 3: "30" }, new Set([2]));
    expect(rows.map((row) => row.state)).toEqual(["known", "chosen", "chosen"]);
    expect(receiptMapping(rows)).toEqual({ 1: 10, 2: 20, 3: 30 });
    expect(tallyText(rows)).toBe("3 recunoscute");
  });

  it("ce alege omul bate ce a recunoscut DM", () => {
    expect(incomingRows(lines, match, { 1: 99 }, new Set())[0]).toMatchObject({ product: 99, state: "chosen" });
  });

  it("pana vine raspunsul serverului niciun rand nu are produs", () => {
    expect(incomingRows(lines, null, {}, new Set()).every((row) => row.state === "none")).toBe(true);
  });
});

describe("produsul nou din factura", () => {
  it("ia denumirea, unitatea si TVA; codul furnizorului e cod de bare doar daca arata ca unul", () => {
    expect(productFromLine({ name: "Cablu  HDMI , 2m", unit: "buc", vat_rate: "20.00", code: "5099206027282" }))
      .toEqual({ name: "Cablu HDMI, 2m", unit: "buc", vat_rate: "20", barcode: "5099206027282" });
    expect(productFromLine({ name: "Scaun", unit: "", vat_rate: "8.00", code: "X-1" })).toEqual({ name: "Scaun", unit: "", vat_rate: "8" });
  });

  it("ciorna serverului da denumirea, grupa si felul in stilul nomenclatorului", () => {
    const draft = { name: 'Monitor 32" SAMSUNG S32D700, Black', group: 7, unit: "buc", kind: "goods", tracks_serials: true, warranty_months: 24 };
    expect(productFromLine({ name: '32" SAMSUNG S32D700, Black,VA', unit: "buc.", vat_rate: "20.00", code: "1" }, draft))
      .toEqual({ name: 'Monitor 32" SAMSUNG S32D700, Black', unit: "buc", vat_rate: "20", group: 7, kind: "goods", tracks_serials: true, warranty_months: 24 });
  });

  it("curata denumirea si scoate cuvintele pentru cautare", () => {
    expect(cleanName("  Monitor   Dell  P2425H ")).toBe("Monitor Dell P2425H");
    expect(searchHint("Monitor Dell P2425H 24 inch IPS")).toBe("Monitor Dell P2425H");
    const products = [{ code: "MON-24", name: "Monitor 24 inch" }];
    expect(searchHint("Monitor Dell 24 furnizor", products)).toBe("Monitor");
    expect(searchHint("Scaun de birou", products)).toBe("");
  });
});

describe("fereastra facturii primite: ordinea și cuvintele comune", () => {
  it("rândurile care cer atenție stau primele, cu numărul lor din factură", () => {
    const rows = [{ state: "known", line: { id: 1 } }, { state: "none", line: { id: 2 } }, { state: "proposed", line: { id: 3 } }, { state: "chosen", line: { id: 4 } }];
    expect(attentionFirst(rows).map((row) => [row.line.id, row.number])).toEqual([[2, 2], [3, 3], [4, 4], [1, 1]]);
  });

  it("cuvintele pe care le au ambele denumiri sunt marcate", () => {
    const parts = sharedParts('27" BenQ GW2790P, Black, IPS', 'Monitor 27" BenQ GW2790P, IPS, Black');
    expect(parts.filter((part) => part.shared).map((part) => part.text)).toEqual(["27", "BenQ", "GW2790P", "Black", "IPS"]);
    expect(parts.map((part) => part.text).join("")).toBe('27" BenQ GW2790P, Black, IPS');
    expect(sharedParts("Servicii de transport", "").every((part) => !part.shared)).toBe(true);
  });

  it("fișa unui serviciu nu are serii și garanție", () => {
    const made = serviceFromLine({ name: "Servicii de livrare", unit: "buc", vat_rate: "20", code: "1" }, { name: "Servicii de livrare", unit: "buc", group: 7, kind: "goods", tracks_serials: true, warranty_months: 24 });
    expect(made).toMatchObject({ kind: "service", tracks_serials: false, warranty_months: null, group: null, name: "Servicii de livrare" });
  });
});
