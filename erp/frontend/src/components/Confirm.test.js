import { afterEach, describe, expect, it, vi } from "vitest";
import { confirmAction, confirmed } from "./Confirm.jsx";

describe("confirmed", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("ruleaza actiunea doar dupa confirmare", async () => {
    const work = vi.fn(() => "gata");
    vi.stubGlobal("window", { confirm: vi.fn(() => false) });
    expect(await confirmed({ title: "Ștergi?" }, work)("rand")).toBeUndefined();
    expect(work).not.toHaveBeenCalled();
    vi.stubGlobal("window", { confirm: vi.fn(() => true) });
    expect(await confirmed({ title: "Ștergi?" }, work)("rand")).toBe("gata");
    expect(work).toHaveBeenCalledWith("rand");
  });

  it("arata titlul si mesajul cand fereastra aplicatiei nu e deschisa", async () => {
    const ask = vi.fn(() => true);
    vi.stubGlobal("window", { confirm: ask });
    await confirmAction({ title: "Ștergi grupa?", message: "Se șterge definitiv." });
    expect(ask).toHaveBeenCalledWith("Ștergi grupa?\n\nSe șterge definitiv.");
  });
});
