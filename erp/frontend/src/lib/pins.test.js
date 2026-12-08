import { describe, expect, it } from "vitest";
import { emptyDesk, hideNotice, pinnedCommands, pinnedWindows, storeDesk, toggleCommand, toggleWindow, visibleNotices } from "./pins.js";

function memory() {
  const data = new Map();
  return { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)) };
}

describe("comenzi in bara rapida", () => {
  it("se pun si se scot cu aceeasi alegere, pe utilizator", () => {
    const store = memory();
    expect(toggleCommand("ana", "Stare depozit", store)).toEqual(["Stare depozit"]);
    expect(toggleCommand("ana", "Cursuri valutare", store)).toEqual(["Stare depozit", "Cursuri valutare"]);
    expect(toggleCommand("ana", "Stare depozit", store)).toEqual(["Cursuri valutare"]);
    expect(pinnedCommands("ion", store)).toEqual([]);
  });

  it("raman cel mult opt", () => {
    const store = memory();
    for (let n = 1; n <= 10; n += 1) toggleCommand("ana", `Comanda ${n}`, store);
    expect(pinnedCommands("ana", store)).toHaveLength(8);
    expect(pinnedCommands("ana", store)[0]).toBe("Comanda 3");
  });
});

describe("ferestre deschise la pornire", () => {
  it("se fixeaza si se desprind; un document nou nu se poate fixa", () => {
    const store = memory();
    const stock = { key: "stock", title: "Stare depozit", view: { kind: "stock" } };
    expect(toggleWindow("ana", stock, store)).toEqual([stock]);
    expect(toggleWindow("ana", { key: "new-1", title: "Factură nouă", view: { kind: "document" } }, store)).toEqual([stock]);
    expect(toggleWindow("ana", stock, store)).toEqual([]);
    store.setItem("erp-pinned-windows-ana", "{stricat");
    expect(pinnedWindows("ana", store)).toEqual([]);
  });
});

describe("notificari ascunse", () => {
  it("raman ascunse doar pana maine", () => {
    const store = memory();
    const notices = [{ kind: "scanned", doc: 7 }, { kind: "onec" }];
    hideNotice("ana", notices[0], "2026-11-17", store);
    expect(visibleNotices("ana", notices, "2026-11-17", store)).toEqual([notices[1]]);
    expect(visibleNotices("ana", notices, "2026-11-18", store)).toEqual(notices);
    hideNotice("ana", notices[1], "2026-11-18", store);
    expect(visibleNotices("ana", notices, "2026-11-18", store)).toEqual([notices[0]]);
  });
});

describe("alegerile tinute pe cont", () => {
  it("ajung si pe acest calculator", () => {
    const store = memory();
    storeDesk("ana", { commands: ["Stare depozit"], windows: [{ key: "stock", title: "Stare depozit", view: { kind: "stock" } }], recent: [] }, store);
    expect(pinnedCommands("ana", store)).toEqual(["Stare depozit"]);
    expect(pinnedWindows("ana", store).map((w) => w.key)).toEqual(["stock"]);
  });

  it("contul gol primeste ce era pe calculator", () => {
    expect(emptyDesk({ commands: [], windows: [], recent: [], seen_version: "x" })).toBe(true);
    expect(emptyDesk(null)).toBe(true);
    expect(emptyDesk({ commands: ["Stare depozit"] })).toBe(false);
  });
});
