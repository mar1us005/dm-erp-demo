import { describe, expect, it, vi } from "vitest";
import { blankMenu, keyAction, keyHint, listMenu, markParts, neighbours } from "./rowList.js";

const labels = (items) => items.map((item) => (item === "-" ? "-" : item.label));

describe("listMenu", () => {
  const row = { id: 1 };

  it("are aceeasi ordine in orice lista: deschide, nou, copie, ale listei, copiere, stergere", () => {
    const items = listMenu({
      row, open: vi.fn(), create: vi.fn(), copy: vi.fn(), remove: vi.fn(), newLabel: "Articol nou",
      extra: [{ label: "Fă-l de bază", onSelect: vi.fn() }], copies: [{ label: "Copiază rândul", onSelect: vi.fn() }],
    });
    expect(labels(items)).toEqual(["Deschide", "Articol nou", "Copiază ca nou", "-", "Fă-l de bază", "-", "Copiază rândul", "-", "Șterge"]);
    expect(items.filter((item) => item !== "-").map((item) => item.keys)).toEqual(["Enter", "Insert", "F9", undefined, undefined, "Delete"]);
  });

  it("arata doar ce stie lista sa faca", () => {
    expect(labels(listMenu({ row, open: vi.fn() }))).toEqual(["Deschide"]);
    expect(listMenu({ row })).toEqual([]);
  });

  it("lasa stergerea stinsa cand randul nu se poate sterge", () => {
    const items = listMenu({ row, remove: vi.fn(), canRemove: () => false });
    expect(items.at(-1)).toMatchObject({ label: "Șterge", disabled: true });
  });

  it("pe mai multe randuri sterge doar ce se poate si nu ofera deschiderea", () => {
    const remove = vi.fn();
    const group = [{ id: 1, used: 0 }, { id: 2, used: 3 }, { id: 3, used: 0 }];
    const items = listMenu({ row: group[0], group, open: vi.fn(), copy: vi.fn(), remove, canRemove: (r) => !r.used });
    expect(labels(items)).toEqual(["Șterge 2 rânduri"]);
    items[0].onSelect();
    expect(remove).toHaveBeenCalledWith([group[0], group[2]]);
  });

  it("da randul actiunii alese", () => {
    const open = vi.fn();
    listMenu({ row, open })[0].onSelect();
    expect(open).toHaveBeenCalledWith(row);
  });
});

describe("blankMenu", () => {
  it("ofera randul nou si copierea tabelului", () => {
    expect(labels(blankMenu({ create: vi.fn(), newLabel: "Contract nou", copies: [{ label: "Copiază tot tabelul", onSelect: vi.fn() }] })))
      .toEqual(["Contract nou", "-", "Copiază tot tabelul"]);
    expect(blankMenu({})).toEqual([]);
  });
});

describe("keyAction", () => {
  const key = (name, more = {}) => ({ key: name, ctrlKey: false, altKey: false, metaKey: false, shiftKey: false, ...more });

  it("leaga aceleasi taste in toate listele", () => {
    expect(["Enter", "Insert", "F9", "F2", "Delete", "ArrowDown", "ArrowUp", "ContextMenu"].map((name) => keyAction(key(name))))
      .toEqual(["open", "new", "copy", "rename", "delete", "down", "up", "menu"]);
  });

  it("stie Ctrl+A si Shift+F10 si lasa restul combinatiilor in pace", () => {
    expect(keyAction(key("a", { ctrlKey: true }))).toBe("all");
    expect(keyAction(key("F10", { shiftKey: true }))).toBe("menu");
    expect(keyAction(key("Enter", { ctrlKey: true }))).toBe(null);
    expect(keyAction(key("x"))).toBe(null);
  });
});

describe("markParts", () => {
  it("desparte textul in bucati gasite si negasite, fara sa tina cont de litere mari", () => {
    expect(markParts("Chirie birou", "BIR")).toEqual([{ text: "Chirie ", hit: false }, { text: "bir", hit: true }, { text: "ou", hit: false }]);
    expect(markParts("Chirie", "")).toEqual([{ text: "Chirie", hit: false }]);
    expect(markParts("aXa", "a")).toEqual([{ text: "a", hit: true }, { text: "X", hit: false }, { text: "a", hit: true }]);
    expect(markParts(null, "a")).toEqual([]);
  });
});

describe("keyHint", () => {
  it("arata doar tastele pe care lista le stie", () => {
    expect(keyHint({ open: true, create: true, remove: true })).toBe("Enter deschide · Insert nou · Delete șterge");
    expect(keyHint({})).toBe("");
  });
});

describe("neighbours", () => {
  it("schimba ordinea cu vecinul si nu iese din lista", () => {
    const rows = [{ id: 1, order: 10 }, { id: 2, order: 20 }, { id: 3, order: 20 }];
    expect(neighbours(rows, 2, -1)).toEqual([{ id: 2, order: 10 }, { id: 1, order: 20 }]);
    expect(neighbours(rows, 2, 1)).toEqual([{ id: 2, order: 21 }, { id: 3, order: 20 }]);
    expect(neighbours(rows, 1, -1)).toEqual([]);
  });
});
