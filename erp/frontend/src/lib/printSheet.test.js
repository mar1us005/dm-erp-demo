import { describe, expect, it } from "vitest";
import { sheetHtml, sheetModel } from "./printSheet.js";

const cells = [
  ["Serie și număr", "Data", "Furnizor", "Cod fiscal", "Total", "Produse"],
  ["AAA 000000001", "16.11.2026", "\"FURNIZOR ALFA\" S.A.", "1000000000011", "30.030,00", "—"],
  ["AAA 000000002", "26.10.2026", "\"FURNIZOR BETA\" S.R.L.", "1000000000012", "22.737,50", "1 din 1 recunoscute"],
  ["AAA 000000003", "21.10.2026", "\"FURNIZOR GAMA\" S.R.L.", "1000000000013", "478,73", "0 din 1 recunoscute"],
];

describe("foaia tipărită a unei liste", () => {
  it("aliniază la dreapta sumele, nu și codurile fiscale", () => {
    const sheet = sheetModel("e-Factura primite", cells);
    expect(sheet.columns.map((c) => c.kind)).toEqual(["text", "date", "text", "code", "money", "text"]);
  });

  it("numără rândurile și adună coloanele de sume", () => {
    const sheet = sheetModel("e-Factura primite", cells);
    expect(sheet.rows).toHaveLength(3);
    expect(sheet.count).toBe("3 rânduri");
    expect(sheet.totals).toEqual(["Total", "", "", "", "53.246,23", ""]);
  });

  it("alege foaia culcată când coloanele sunt multe", () => {
    expect(sheetModel("x", cells).landscape).toBe(false);
    const wide = cells.map((row) => [...row, ...row]);
    expect(sheetModel("x", wide).landscape).toBe(true);
  });

  it("fără coloane de sume nu pune rând de total", () => {
    expect(sheetModel("x", [["Nume", "Cod"], ["A", "1"]]).totals).toBeNull();
    expect(sheetModel("x", [["Nume"], ["A"]]).count).toBe("1 rând");
  });

  it("foaia gata de tipar scapa textul celulelor", () => {
    const html = sheetHtml("Listă <b>", [["Nume"], ["<img src=x onerror=alert(1)>"]]);
    expect(html).toContain("&lt;img src=x");
    expect(html).not.toContain("<img");
    expect(html).toContain("<title>Listă &lt;b&gt;</title>");
  });
});
