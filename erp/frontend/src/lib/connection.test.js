import { describe, expect, it, vi } from "vitest";
import { delayFor, isDown, markDown, markUp, reachable, subscribe, unreachableStatus, untilUp } from "./connection.js";

describe("legătura cu serverul", () => {
  it("verifică tot mai rar, cel mult la 15 secunde", () => {
    expect(delayFor(0)).toBe(2000);
    expect(delayFor(3)).toBe(8000);
    expect(delayFor(40)).toBe(15000);
  });

  it("502, 503 și 504 înseamnă server lipsă, nu cerere greșită", () => {
    expect([502, 503, 504].every(unreachableStatus)).toBe(true);
    expect([400, 403, 404, 500].some(unreachableStatus)).toBe(false);
  });

  it("anunță căderea o dată și revenirea o dată, iar cine așteaptă pornește la revenire", async () => {
    vi.useFakeTimers();
    const seen = [];
    const stop = subscribe((state) => seen.push(state));
    markDown();
    markDown();
    expect(isDown()).toBe(true);
    let back = false;
    const waiting = untilUp().then(() => { back = true; });
    await Promise.resolve();
    expect(back).toBe(false);
    markUp();
    await waiting;
    expect(back).toBe(true);
    expect(seen).toEqual([true, false]);
    stop();
    vi.useRealTimers();
  });

  it("serverul e acolo doar dacă răspunde", async () => {
    expect(await reachable(async () => ({ ok: true, status: 200 }))).toBe(true);
    expect(await reachable(async () => ({ ok: false, status: 502 }))).toBe(false);
    expect(await reachable(async () => { throw new TypeError("Failed to fetch"); })).toBe(false);
  });
});
