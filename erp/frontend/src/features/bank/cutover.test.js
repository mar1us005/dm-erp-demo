import { describe, expect, it } from "vitest";
import { canReset } from "../admin/Reset.jsx";
import { balancesAgree, dayState, VIEWS } from "./BankJournal.jsx";
import { cutoverSummary, toPrepare } from "./Cutover.jsx";

describe("trecerea bancii pe DM", () => {
  it("spune unde e trecerea", () => {
    expect(cutoverSummary({ day: null })).toMatch(/încă în 1C/);
    expect(cutoverSummary({ day: "2026-11-01", drafts: 3, posted: 0 })).toBe("Banca se ține în DM din 01.11.2026. 3 solduri inițiale așteaptă să fie înregistrate.");
    expect(cutoverSummary({ day: "2026-11-01", drafts: 0, posted: 5 })).toMatch(/5 solduri inițiale sunt înregistrate/);
  });

  it("pregateste doar soldurile care lipsesc si nu sunt zero", () => {
    const rows = [{ id: 1, opening: "100.00" }, { id: 2, opening: "0.00" }, { id: 3, opening: null }, { id: 4, opening: "-5.00", done: true }, { id: 5, opening: "-7.00" }];
    expect(toPrepare(rows).map((row) => row.id)).toEqual([1, 5]);
  });

  it("ziua dinaintea trecerii nu mai e de rezolvat: a ramas in 1C", () => {
    const old = { closed: true, new: 2, ready: 1, lines: 3, ignored: 0, in1c: 0 };
    expect(dayState(old)).toEqual(["", "rămasă în 1C"]);
    // Contul care nu e principal nu merge in 1C: ziua inregistrata e gata, nu „de trimis”.
    const done = { lines: 3, ignored: 0, in1c: 0, new: 0, ready: 0 };
    expect(dayState(done)[1]).toBe("de trimis în 1C");
    expect(dayState(done, { in_1c: false })).toEqual(["ok", "doar în DM"]);
    const view = (code) => VIEWS.find(([key]) => key === code)[2];
    expect(view("new")(old)).toBe(false);
    expect(view("ready")(old)).toBe(false);
    expect(view("posted")(old)).toBe(true);
    expect(view("new")({ ...old, closed: false })).toBe(true);
  });

  it("cardul contului arata cand banca, DM si 1C nu au aceeasi suma", () => {
    const card = { bank: { balance: "234548.78" }, dm: "234548.78", onec: { balance: "234548.78" } };
    expect(balancesAgree(card)).toBe(true);
    expect(balancesAgree({ ...card, dm: "462737.44" })).toBe(false);
    expect(balancesAgree({ ...card, onec: null })).toBe(true);
    expect(balancesAgree({ ...card, onec: { balance: "234481.22" } })).toBe(false);
  });

  it("resetarea cere ziua, cuvantul scris de mana si parola", () => {
    const form = { day: "2026-11-01", confirm: " reseteaza ", password: "x" };
    expect(canReset(form)).toBe(true);
    expect(canReset({ ...form, confirm: "da" })).toBe(false);
    expect(canReset({ ...form, password: "" })).toBe(false);
    expect(canReset({ ...form, day: "2999-01-01" })).toBe(false);
    expect(canReset({ ...form, day: "" })).toBe(false);
  });
});
