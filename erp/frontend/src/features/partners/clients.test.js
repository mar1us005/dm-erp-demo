import { describe, expect, it } from "vitest";
import { cardTiles, clientWarning, filterPartners, fullCode, mergeTargets, overLimit, sameCode, vendorsFirst } from "./clients.js";

const money = (value) => Number(value).toFixed(2);

describe("lista de parteneri", () => {
  const rows = [
    { id: 1, name: "Alfa", balance: "500", credit_limit: "300", fiscal_code: "1003600000002" },
    { id: 2, name: "Beta", balance: "-200", credit_limit: null, fiscal_code: "" },
    { id: 3, name: "Alfa Grup", balance: "0", credit_limit: "0", fiscal_code: "1003600000002" },
  ];

  it("filtreaza dupa datorii si limita", () => {
    expect(filterPartners(rows, {}).length).toBe(3);
    expect(filterPartners(rows, { debt: true }).map((r) => r.id)).toEqual([1]);
    expect(filterPartners(rows, { over: true }).map((r) => r.id)).toEqual([1]);
  });

  it("peste limita e doar cine are limita si o depaseste", () => {
    expect(overLimit(rows[0])).toBe(true);
    expect(overLimit(rows[1])).toBe(false);
    expect(overLimit(rows[2])).toBe(false);
  });

  it("gaseste partenerul care are deja codul fiscal", () => {
    expect(sameCode(rows, " 1003600000002 ")?.id).toBe(1);
    expect(sameCode(rows, "1003600000002", 1)?.id).toBe(3);
    expect(sameCode(rows, "")).toBeNull();
    expect(sameCode(rows, "999")).toBeNull();
  });

  it("codul fiscal complet are 13 cifre", () => {
    expect(fullCode("1003600000002")).toBe(true);
    expect(fullCode("10036")).toBe(false);
    expect(fullCode("100360000000A")).toBe(false);
  });

  it("la alegerea furnizorului vin intai agentii de la care s-a mai cumparat", () => {
    const all = [...rows, { id: 4, name: "Zeta", disabled: true }];
    expect(vendorsFirst(all, [2, null, 2]).map((r) => r.id)).toEqual([2, 1, 3]);
    expect(vendorsFirst(all, []).map((r) => r.id)).toEqual([1, 3, 2]);
  });

  it("la unire propune intai agentii cu acelasi cod fiscal", () => {
    const targets = mergeTargets([...rows, { id: 4, name: "Zeta", fiscal_code: "", disabled: true }], rows[2]);
    expect(targets.map((r) => r.id)).toEqual([1, 2]);
  });
});

describe("pagina partenerului", () => {
  it("arata ce datoreaza, ce e intarziat si cat din limita a folosit", () => {
    const tiles = cardTiles({ balance: "1200", overdue: "300", overdue_days: 5, credit_limit: "1000", limit_used: 120, sales_12m: "300", last_sale: "2026-10-24", price_list: "" }, money);
    expect(tiles.map((t) => t.label)).toEqual(["Ne datorează", "Întârziat", "Limită de credit", "Vânzări în 12 luni", "Grila de preț"]);
    expect(tiles[1]).toMatchObject({ value: "300.00", note: "de 5 zile", tone: "dead" });
    expect(tiles[2]).toMatchObject({ note: "folosită 120%", tone: "dead" });
    expect(tiles[3].note).toBe("ultima: 24.10.2026");
    expect(tiles[4].value).toBe("Retail");
  });

  it("fara datorii nu sperie pe nimeni", () => {
    const tiles = cardTiles({ balance: "-50", overdue: "0", overdue_days: 0, credit_limit: null, limit_used: null, sales_12m: "0", last_sale: null }, money);
    expect(tiles[0]).toMatchObject({ label: "Îi datorăm", value: "50.00", tone: "" });
    expect(tiles[1]).toMatchObject({ value: "—", note: "nimic scadent", tone: "" });
    expect(tiles[2].note).toBe("fără limită");
  });
});

describe("avertizarea de la facturare", () => {
  it("spune ce e intarziat si daca limita e atinsa", () => {
    expect(clientWarning({ balance: "900", overdue: "300", overdue_days: 1, limit_used: 100 }, money))
      .toEqual({ tone: "warn", text: "Clientul are 300.00 lei întârziați de 1 zi și a folosit 100% din limita de credit." });
    expect(clientWarning({ balance: "900", overdue: "0", limit_used: 40 }, money)).toEqual({ tone: "info", text: "Clientul ne datorează 900.00 lei." });
    expect(clientWarning({ balance: "0", overdue: "0", limit_used: null }, money)).toBeNull();
    expect(clientWarning(null, money)).toBeNull();
  });
});
