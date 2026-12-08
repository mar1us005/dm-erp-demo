import { describe, expect, it, vi } from "vitest";
import { loadWithNetwork, retryOnce } from "./lazy.js";

describe("bucata cerută fără rețea", () => {
  it("așteaptă legătura și încearcă din nou, fără reîncărcarea paginii", async () => {
    let calls = 0;
    const load = async () => { calls += 1; if (calls === 1) throw new TypeError("Failed to fetch"); return { ok: 1 }; };
    const net = { reachable: async () => false, markDown: vi.fn(), untilUp: async () => {} };
    expect(await loadWithNetwork(load, net)).toEqual({ ok: 1 });
    expect(net.markDown).toHaveBeenCalledTimes(1);
    expect(calls).toBe(2);
  });
});

const memory = () => {
  const data = {};
  return { getItem: (key) => data[key] ?? null, setItem: (key, value) => { data[key] = value; } };
};

describe("bucata de program care nu vine", () => {
  it("reîncarcă pagina o singură dată", () => {
    const storage = memory();
    const reload = vi.fn();
    retryOnce(new Error("lipsă"), storage, reload);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(() => retryOnce(new Error("lipsă"), storage, reload)).toThrow("lipsă");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("fără sessionStorage arată eroarea, nu reîncarcă", () => {
    const broken = { getItem: () => { throw new Error("blocat"); }, setItem: () => {} };
    const reload = vi.fn();
    expect(() => retryOnce(new Error("lipsă"), broken, reload)).toThrow("lipsă");
    expect(reload).not.toHaveBeenCalled();
  });
});
