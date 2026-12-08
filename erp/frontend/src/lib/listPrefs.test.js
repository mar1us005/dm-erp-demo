import { beforeEach, describe, expect, it, vi } from "vitest";
import { cleanLists, listPref, loadListPrefs, setListPref } from "./listPrefs.js";

describe("alegerile listelor", () => {
  beforeEach(() => loadListPrefs({}));

  it("da valoarea implicita pana se alege altceva", () => {
    expect(listPref("contracts", "filter", "open")).toBe("open");
    setListPref("contracts", "filter", "all", vi.fn());
    expect(listPref("contracts", "filter", "open")).toBe("all");
  });

  it("trimite pe cont toate listele, nu doar cea schimbata", () => {
    const send = vi.fn();
    setListPref("contracts", "filter", "all", send);
    setListPref("categories", "sort", { key: "name", direction: "desc" }, send);
    expect(send).toHaveBeenLastCalledWith({ contracts: { filter: "all" }, categories: { sort: { key: "name", direction: "desc" } } });
  });

  it("ia de pe cont ce a fost ales pe alt calculator", () => {
    loadListPrefs({ prices: { stock: true }, stricat: "x" });
    expect(listPref("prices", "stock", false)).toBe(true);
    expect(cleanLists({ a: { x: 1 }, b: null, c: [1] })).toEqual({ a: { x: 1 } });
  });
});
