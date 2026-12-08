import { afterEach, describe, expect, it, vi } from "vitest";
import { OFFLINE, request } from "./api.js";
import { isDown, markUp } from "./connection.js";

const answer = (status, text) => async () => ({ ok: status < 400, status, text: async () => text });

describe("cererile către server", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    markUp();
  });

  it("rețeaua căzută dă mesajul de legătură și pornește banda", async () => {
    vi.stubGlobal("fetch", async () => { throw new TypeError("Failed to fetch"); });
    await expect(request("/api/x/", { anonymous: true })).rejects.toThrow(OFFLINE);
    expect(isDown()).toBe(true);
  });

  it("serverul în repornire (502) e tot lipsă de legătură", async () => {
    vi.stubGlobal("fetch", answer(502, "<html>Bad Gateway</html>"));
    await expect(request("/api/x/", { anonymous: true })).rejects.toThrow(OFFLINE);
    expect(isDown()).toBe(true);
  });

  it("o pagină de eroare HTML devine un mesaj citibil", async () => {
    vi.stubGlobal("fetch", answer(500, "<html>Server Error</html>"));
    await expect(request("/api/x/", { anonymous: true })).rejects.toThrow("Eroare de server (cod 500).");
    expect(isDown()).toBe(false);
  });

  it("un răspuns bun închide banda", async () => {
    vi.stubGlobal("fetch", async () => { throw new TypeError("Failed to fetch"); });
    await request("/api/x/", { anonymous: true }).catch(() => {});
    vi.stubGlobal("fetch", answer(200, '{"ok": true}'));
    expect(await request("/api/x/", { anonymous: true })).toEqual({ ok: true });
    expect(isDown()).toBe(false);
  });
});
