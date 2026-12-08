import { describe, expect, it } from "vitest";
import { correctionText, dayParts, dayTotals, dealerCell, flags, monthTitle, shiftMonth, sourceLabel } from "./ratesView.js";

describe("ecranul Cursuri valutare", () => {
  it("trece de la o luna la alta si le numeste", () => {
    expect(shiftMonth("2026-01", -1)).toBe("2025-12");
    expect(shiftMonth("2026-12", 1)).toBe("2027-01");
    expect(monthTitle("2026-11")).toBe("noiembrie 2026");
  });

  it("scrie ziua scurt, cu ziua saptamanii si sfarsitul de saptamana marcat", () => {
    expect(dayParts("2026-11-13")).toEqual({ day: "13", week: "vi", weekend: false, full: "vineri, 13 noiembrie 2026" });
    expect(dayParts("2026-11-14").weekend).toBe(true);
  });

  it("arata de unde vine cursul dilerului", () => {
    expect(dealerCell({ rate: "17.6500", source: "report", count: 2, low: "17.5000", high: "17.7000" }))
      .toEqual({ text: "17,6500", tone: "report", title: "Din raportul dilerului: media a 2 operațiuni, între 17,5000 și 17,7000" });
    expect(dealerCell({ rate: "17.6000", source: "report", count: 1, low: "17.6000", high: "17.6000" }).title)
      .toBe("Din raportul dilerului: o operațiune");
    expect(dealerCell({ rate: "17.6500", source: "carried" }))
      .toEqual({ text: "17,6500", tone: "carried", title: "Zi fără operațiuni: rămâne ultimul curs din raport" });
    expect(dealerCell({ rate: "18.3800", source: "estimate" }))
      .toEqual({ text: "≈ 18,3800", tone: "estimate", title: "Estimare: cursul maib (vinde). Raportul dilerului pentru această zi încă n-a fost încărcat" });
    expect(dealerCell({ rate: "18.1762", source: "bnm" }).title).toContain("cursul BNM");
    expect(dealerCell(undefined)).toEqual({ text: "—", tone: "none", title: "" });
  });

  it("scrie corectia cu semn si valuta", () => {
    expect(correctionText("-0.57", "USD")).toBe("−0,57 USD");
    expect(correctionText("6.3", "EUR")).toBe("+6,30 EUR");
    expect(correctionText("0", "USD")).toBe("0,00 USD");
    expect(correctionText(null, "USD")).toBe("—");
  });

  it("numeste sursa cursului unui document", () => {
    expect(sourceLabel("agent")).toBe("din raport");
    expect(sourceLabel("dealer")).toBe("cursul zilei");
    expect(sourceLabel("estimate")).toBe("estimat maib");
    expect(sourceLabel("bnm")).toBe("BNM");
  });

  it("marcheaza zilele cu operatiuni in raport si pe cele cu semnale", () => {
    const day = { date: "2026-03-05", rates: { USD: { dealers: { 7: { source: "report" } } }, EUR: { dealers: {} } } };
    const quiet = { date: "2026-03-06", rates: { USD: { dealers: { 7: { source: "carried" } } }, EUR: { dealers: {} } } };
    const signals = [{ date: "2026-03-06", text: "ceva" }];
    expect(flags(day, signals)).toEqual({ report: true, signals: 0 });
    expect(flags(quiet, signals)).toEqual({ report: false, signals: 1 });
  });

  it("aduna corectiile unei zile pe valute", () => {
    expect(dayTotals({ count: 2, USD: "-6.86", EUR: "1.5" })).toEqual([["USD", "-6.86"], ["EUR", "1.5"]]);
    expect(dayTotals({ count: 0 })).toEqual([]);
    expect(dayTotals(undefined)).toEqual([]);
  });
});
