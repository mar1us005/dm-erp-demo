import { describe, expect, it } from "vitest";
import { DEFAULTS, apply, clean, keepWindows, keptWindows, resolveTheme } from "./display.js";

describe("setarile de afisare", () => {
  it("pastreaza doar valorile cunoscute", () => {
    expect(clean({ theme: "dark", scale: "400", hack: 1 })).toEqual({ ...DEFAULTS, theme: "dark" });
    expect(clean(null)).toEqual(DEFAULTS);
  });
  it("tema automata urmeaza Windows", () => {
    expect(resolveTheme("auto", true)).toBe("dark");
    expect(resolveTheme("auto", false)).toBe("light");
    expect(resolveTheme("contrast", true)).toBe("contrast");
  });
  it("pune setarile pe radacina si marimea ca zoom", () => {
    const props = {};
    const root = { dataset: {}, style: { setProperty: (k, v) => { props[k] = v; } } };
    apply({ theme: "dark", accent: "blue", scale: "125", density: "compact" }, root);
    expect(root.dataset).toMatchObject({ theme: "dark", accent: "blue", density: "compact", toolbar: "both" });
    expect(props["--zoom"]).toBe("1.25");
    apply({}, root);
    expect(props["--zoom"]).toBe("1");
  });
  it("tine minte ferestrele, fara documentele noi si tiparirile", () => {
    const store = {};
    globalThis.localStorage = { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } };
    keepWindows("ana", [
      { key: "products", title: "Produse", view: { kind: "directory" } },
      { key: "new-3", title: "Factură nouă", view: { kind: "document" } },
      { key: "print-5", title: "Print", view: { kind: "print" } },
    ]);
    expect(keptWindows("ana").map((w) => w.key)).toEqual(["products"]);
  });
});

import { PRESETS, localScale, presetOf, setLocalScale } from "./display.js";
import { money, setGrouping } from "./format.js";

describe("optiunile noi de afisare", () => {
  it("tema dupa ora e intunecata seara si noaptea", () => {
    expect(resolveTheme("night", false, 12)).toBe("light");
    expect(resolveTheme("night", false, 19)).toBe("dark");
    expect(resolveTheme("night", false, 6)).toBe("dark");
    expect(resolveTheme("night", false, 7)).toBe("light");
  });

  it("recunoaste aspectul gata facut", () => {
    expect(presetOf(DEFAULTS)).toBe("Clasic");
    expect(presetOf({ ...DEFAULTS, ...PRESETS[1][1] })).toBe("Compact");
    expect(presetOf({ ...DEFAULTS, density: "compact" })).toBe("");
  });

  it("marimea de pe acest calculator trece inaintea celei de pe cont", () => {
    const data = {};
    const store = { getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = v; }, removeItem: (k) => { delete data[k]; } };
    expect(localScale(store)).toBeNull();
    setLocalScale("125", store);
    expect(localScale(store)).toBe("125");
    data["dm-scale-local"] = "400";
    expect(localScale(store)).toBeNull();
    setLocalScale("", store);
    expect(localScale(store)).toBeNull();
  });

  it("desparte miile cum a ales omul", () => {
    setGrouping("space");
    expect(money(1234.5)).toBe("1\u00a0234,50");
    setGrouping("dot");
    expect(money(1234.5)).toBe("1.234,50");
  });
});
