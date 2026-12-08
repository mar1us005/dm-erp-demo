import { describe, expect, it } from "vitest";
import { closedPush, dirtyKeys, markDirty, moveTab, saveable, shortTitle, stepKey, toRight, windowIcon } from "./windows.js";

const list = [{ key: "a" }, { key: "b" }, { key: "c" }];

describe("trecerea intre ferestre", () => {
  it("merge la urmatoarea si la cea dinainte, in cerc", () => {
    expect(stepKey(list, "a", 1)).toBe("b");
    expect(stepKey(list, "c", 1)).toBe("a");
    expect(stepKey(list, "a", -1)).toBe("c");
  });

  it("de pe pagina de start intra pe prima sau pe ultima; fara ferestre ramane pe start", () => {
    expect(stepKey(list, null, 1)).toBe("a");
    expect(stepKey(list, null, -1)).toBe("c");
    expect(stepKey([], null, 1)).toBe(null);
  });
});

describe("filele", () => {
  it("muta o fila inaintea alteia, in ambele sensuri", () => {
    expect(moveTab(list, "c", "a").map((w) => w.key)).toEqual(["c", "a", "b"]);
    expect(moveTab(list, "a", "c").map((w) => w.key)).toEqual(["b", "c", "a"]);
    expect(moveTab(list, "a", "a")).toBe(list);
    expect(moveTab(list, "x", "a")).toBe(list);
  });

  it("stie ce e in dreapta unei file", () => {
    expect(toRight(list, "a")).toEqual(["b", "c"]);
    expect(toRight(list, "c")).toEqual([]);
  });

  it("scurteaza titlul documentelor la numarul lor", () => {
    expect(shortTitle({ title: "Factură FAC-000123", view: { kind: "document" } })).toBe("FAC-000123");
    expect(shortTitle({ title: "Factură ciornă", view: { kind: "document" } })).toBe("Factură ciornă");
    expect(shortTitle({ title: "Jurnal: Facturi", view: { kind: "journal" } })).toBe("Facturi");
    expect(shortTitle({ title: "Stare depozit", view: { kind: "stock" } })).toBe("Stare depozit");
  });

  it("alege pictograma dupa felul ferestrei", () => {
    expect(windowIcon({ kind: "document", docType: "invoice" })).toBe("receipt");
    expect(windowIcon({ kind: "journal" })).toBe("book");
    expect(windowIcon({ kind: "necunoscut" })).toBe("window");
  });
});

describe("ferestrele inchise", () => {
  it("tine minte ultimele inchise, fara documente noi nesalvate si fara dubluri", () => {
    let closed = closedPush([], { key: "stock", title: "Stare depozit", view: { kind: "stock" } });
    closed = closedPush(closed, { key: "new-1", title: "Factură nouă", view: { kind: "document" } });
    closed = closedPush(closed, { key: "doc-7", title: "Factură FAC-7", view: { kind: "document", docId: 7 } });
    closed = closedPush(closed, { key: "stock", title: "Stare depozit", view: { kind: "stock" } });
    expect(closed.map((w) => w.key)).toEqual(["doc-7", "stock"]);
  });

  it("un spatiu de lucru tine doar ferestrele care se pot redeschide", () => {
    const windows = [
      { key: "stock", title: "Stare depozit", view: { kind: "stock" }, extra: 1 },
      { key: "new-2", title: "Intrare nouă", view: { kind: "document" } },
      { key: "print-3", title: "Print", view: { kind: "print" } },
    ];
    expect(saveable(windows)).toEqual([{ key: "stock", title: "Stare depozit", view: { kind: "stock" } }]);
  });
});

describe("modificari nesalvate", () => {
  it("tine evidenta ferestrelor cu modificari", () => {
    markDirty("doc-1", true);
    markDirty("doc-2", true);
    markDirty("doc-1", false);
    expect([...dirtyKeys()]).toEqual(["doc-2"]);
    markDirty("doc-2", false);
  });
});
