import { describe, expect, it } from "vitest";
import { install } from "./oldBrowsers.js";

/* Functiile de completare se incearca scotand intai varianta browserului, ca pe un Chrome vechi. */
function without(target, name, run) {
  const saved = Object.getOwnPropertyDescriptor(target, name);
  delete target[name];
  try {
    install(globalThis);
    return run();
  } finally {
    Object.defineProperty(target, name, saved);
  }
}

describe("completari pentru browsere vechi", () => {
  it("at numara si de la coada", () => {
    expect(without(Array.prototype, "at", () => [[1, 2, 3].at(-1), [1, 2, 3].at(0), [].at(0)])).toEqual([3, 1, undefined]);
    expect(without(String.prototype, "at", () => "abc".at(-1))).toBe("c");
  });

  it("replaceAll inlocuieste toate aparitiile", () => {
    expect(without(String.prototype, "replaceAll", () => ["a.b.c".replaceAll(".", ","), "a1b2".replaceAll(/\d/g, "")])).toEqual(["a,b,c", "ab"]);
  });

  it("flatMap si flat desfac un nivel", () => {
    expect(without(Array.prototype, "flatMap", () => [1, 2].flatMap((n) => [n, n * 10]))).toEqual([1, 10, 2, 20]);
    expect(without(Array.prototype, "flat", () => [1, [2, [3]]].flat())).toEqual([1, 2, [3]]);
  });

  it("fromEntries face obiect din perechi", () => {
    expect(without(Object, "fromEntries", () => Object.fromEntries(new Map([["a", 1], ["b", 2]])))).toEqual({ a: 1, b: 2 });
  });

  it("nu inlocuieste ce exista deja", () => {
    const original = Array.prototype.at;
    install(globalThis);
    expect(Array.prototype.at).toBe(original);
  });
});
