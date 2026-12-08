import { describe, expect, it, vi } from "vitest";
import { buttonLabel, rowMenuItems, safeCell, toCsvFile, toTsv } from "./tableMenu.js";

const tools = () => ({ copy: vi.fn(), save: vi.fn() });
const row = (extra = {}) => ({ opens: null, buttons: [], cell: "Laptop", cells: ["L1", "Laptop"], table: [["Cod", "Produs"], ["L1", "Laptop"], ["C1", "Cablu"]], ...extra });
const labels = (items) => items.map((item) => (item === "-" ? "-" : item.label));

describe("meniul de clic dreapta al tabelelor", () => {
  it("pune intai actiunile randului, apoi copierea si salvarea", () => {
    const edit = vi.fn();
    const items = rowMenuItems(row({ opens: vi.fn(), buttons: [{ label: "Modifică", run: edit }, { label: "Șterge", danger: true, run: vi.fn() }] }), tools());
    expect(labels(items)).toEqual(["Deschide", "Modifică", "Șterge", "-", "Copiază celula", "Copiază rândul", "Copiază tot tabelul", "Salvează tabelul ca fișier"]);
    items[1].onSelect();
    expect(edit).toHaveBeenCalled();
    expect(items[2].danger).toBe(true);
  });

  it("nu repeta acelasi buton si sare peste cele fara nume", () => {
    const items = rowMenuItems(row({ buttons: [{ label: "Modifică", run: vi.fn() }, { label: "Modifică", run: vi.fn() }, { label: "", run: vi.fn() }] }), tools());
    expect(labels(items).filter((label) => label === "Modifică")).toHaveLength(1);
  });

  it("intr-un tabel fara actiuni lasa doar copierea", () => {
    expect(labels(rowMenuItems(row({ table: [["L1", "Laptop"]] }), tools()))).toEqual(["Copiază celula", "Copiază rândul"]);
  });

  it("copiaza randul si tabelul gata de lipit in Excel", () => {
    const kit = tools();
    const items = rowMenuItems(row(), kit);
    items.find((item) => item.label === "Copiază rândul").onSelect();
    items.find((item) => item.label === "Copiază tot tabelul").onSelect();
    expect(kit.copy).toHaveBeenNthCalledWith(1, "L1\tLaptop");
    expect(kit.copy).toHaveBeenNthCalledWith(2, "Cod\tProdus\r\nL1\tLaptop\r\nC1\tCablu");
  });

  it("nu lasa o celula sa devina formula", () => {
    expect(safeCell("=1+1")).toBe("'=1+1");
    expect(safeCell("Laptop")).toBe("Laptop");
    expect(toTsv([["@x", "a\nb"]])).toBe("'@x\ta b");
    expect(toCsvFile([['a"b', "-5"]]).slice(1)).toBe('"a""b";"\'-5"');
  });

  it("numeste butonul dupa text, apoi dupa eticheta", () => {
    expect(buttonLabel(" Parolă  nouă ", "", "")).toBe("Parolă nouă");
    expect(buttonLabel("", "Șterge SN1", "")).toBe("Șterge SN1");
    expect(buttonLabel("", "", "Deschide")).toBe("Deschide");
  });
});
