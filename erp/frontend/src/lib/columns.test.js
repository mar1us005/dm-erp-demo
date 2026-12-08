import { describe, expect, it } from "vitest";
import {
  TEMPLATES, cleanColumns, columnsFor, compile, example, formatValue, moveColumn, newColumn, readable, showProblem, suggestShow, variablesFor,
} from "./columns.js";

const names = variablesFor("products").map((v) => v.name);

describe("formulele coloanelor proprii", () => {
  it("calculeaza cu ordinea obisnuita a operatiilor", () => {
    expect(compile("cost / curs_usd", names).value({ cost: 196.5, curs_usd: 19.65 })).toBeCloseTo(10);
    expect(compile("2 + 3 * 4", names).value({})).toBe(14);
    expect(compile("(2 + 3) * 4", names).value({})).toBe(20);
    expect(compile("-stoc + 10", names).value({ stoc: 4 })).toBe(6);
    expect(compile("pret * 1,2", names).value({ pret: 100 })).toBeCloseTo(120);
    expect(compile("Cost*Stoc", names).value({ cost: 5, stoc: 3 })).toBe(15);
  });

  it("fara valoare sau cu impartire la zero nu arata nimic", () => {
    expect(compile("cost / curs_usd", names).value({ cost: 100, curs_usd: null })).toBeNull();
    expect(compile("cost / curs_usd", names).value({ cost: 100, curs_usd: 0 })).toBeNull();
    expect(compile("cost / stoc", names).value({ cost: 100 })).toBeNull();
  });

  it("spune ce e gresit in formula", () => {
    expect(compile("", names).error).toMatch(/Scrie formula/);
    expect(compile("cost / dolar", names).error).toMatch(/„dolar”/);
    expect(compile("cost /", names).error).toMatch(/neterminată/);
    expect(compile("(cost + 1", names).error).toMatch(/paranteză/);
    expect(compile("cost $ 2", names).error).toMatch(/„\$”/);
    expect(compile("cost 2", names).error).toMatch(/operație/);
    expect(compile("alert(1)", names).error).toBeTruthy();
  });

  it("stie de ce date are nevoie formula", () => {
    expect(compile("cost / curs_usd", names).uses).toEqual(["cost", "curs_usd"]);
  });
});

describe("lista de coloane", () => {
  it("pastreaza doar coloanele corecte", () => {
    const columns = cleanColumns([
      { id: "a1", list: "products", title: "  Cost dolari  ", formula: "cost / curs_usd", show: "cost", digits: 2 },
      { id: "a1", list: "products", title: "Dublura", formula: "cost", show: "always", digits: 2 },
      { id: "b2", list: "nimic", title: "Alta lista", formula: "cost", show: "always", digits: 2 },
      { id: "c3", list: "partners", title: "", formula: "sold", show: "always", digits: 2 },
      { id: "d4", list: "partners", title: "Sold dublu", formula: "sold * 2", show: "ciudat", digits: 9 },
      "gunoi",
    ]);
    expect(columns).toEqual([
      { id: "a1", list: "products", title: "Cost dolari", formula: "cost / curs_usd", show: "cost", digits: 2 },
      { id: "d4", list: "partners", title: "Sold dublu", formula: "sold * 2", show: "always", digits: 2 },
    ]);
    expect(cleanColumns(null)).toEqual([]);
  });

  it("coloana noua porneste goala, pe lista aleasa", () => {
    const column = newColumn("partners", []);
    expect(column).toMatchObject({ list: "partners", title: "", formula: "", show: "always", digits: 2 });
    expect(column.id).toBeTruthy();
  });

  it("da listei coloanele ei, cu valoarea calculata din rand si din cursuri", () => {
    const saved = [
      { id: "a1", list: "products", title: "Cost dolari", formula: "cost / curs_usd", show: "cost", digits: 2 },
      { id: "b2", list: "partners", title: "Sold dublu", formula: "sold * 2", show: "always", digits: 0 },
      { id: "c3", list: "products", title: "Stricata", formula: "cost /", show: "always", digits: 2 },
    ];
    const [column, ...rest] = columnsFor(saved, "products", { withCost: true, rates: { USD: "20" } });
    expect(rest).toEqual([]);
    expect(column).toMatchObject({ key: "x_a1", title: "Cost dolari", num: true, when: "cost" });
    expect(column.value({ avg_cost: "250.00" })).toBeCloseTo(12.5);
    expect(column.value({ avg_cost: null })).toBeNull();
    expect(column.render({ x_a1: 12.5 })).toBe("12,50");
    expect(column.render({ x_a1: null })).toBe("—");
  });

  it("fara drept de cost, coloanele care folosesc costul nu apar", () => {
    const saved = [{ id: "a1", list: "products", title: "Cost dolari", formula: "cost / curs_usd", show: "always", digits: 2 }];
    expect(columnsFor(saved, "products", { withCost: false, rates: {} })).toEqual([]);
  });

  it("coloana aratata mereu nu depinde de comutatoare", () => {
    const saved = [{ id: "b2", list: "partners", title: "Limita dubla", formula: "limita * 2", show: "always", digits: 0 }];
    const [column] = columnsFor(saved, "partners", { withCost: true, rates: {} });
    expect(column.when).toBeUndefined();
    expect(column.value({ credit_limit: "1500" })).toBe(3000);
  });

  it("scrie numarul cu zecimalele alese", () => {
    expect(formatValue(1234.5, 2)).toBe("1.234,50");
    expect(formatValue(1234.5, 0)).toMatch(/^1\.23[45]$/);
    expect(formatValue(null, 2)).toBe("—");
  });
});

describe("ecranul de coloane proprii", () => {
  it("arata formula cu nume omenesti", () => {
    expect(readable("cost / curs_usd", "products")).toBe("Cost unitar ÷ Curs USD");
    expect(readable("(pret - cost) * 100", "products")).toBe("(Preț vânzare − Cost unitar) × 100");
    expect(readable("limita-sold", "partners")).toBe("Limită credit − Sold");
    expect(readable("cost / dolar", "products")).toBe("Cost unitar ÷ dolar");
  });

  it("propune cand se vede coloana, dupa valorile folosite", () => {
    expect(suggestShow("cost / curs_usd", "products")).toBe("cost");
    expect(suggestShow("stoc * 2", "products")).toBe("stock");
    expect(suggestShow("stoc * cost", "products")).toBe("cost");
    expect(suggestShow("cant_1c - 1", "products")).toBe("onec");
    expect(suggestShow("pret * 1.2", "products")).toBe("always");
    expect(suggestShow("limita - sold", "partners")).toBe("always");
    expect(suggestShow("cost /", "products")).toBe("always");
  });

  it("avertizeaza cand coloana ar ramane goala", () => {
    const column = { list: "products", formula: "cost / curs_usd", show: "always" };
    expect(showProblem(column)).toMatch(/butonul Cost/);
    expect(showProblem({ ...column, show: "cost" })).toBe("");
    expect(showProblem({ ...column, show: "stock" })).toMatch(/butonul Cost/);
    expect(showProblem({ list: "products", formula: "stoc * 2", show: "cost" })).toBe("");
    expect(showProblem({ list: "products", formula: "stoc - cant_1c", show: "stock" })).toMatch(/butonul 1C/);
    expect(showProblem({ list: "products", formula: "pret", show: "always" })).toBe("");
  });

  it("da un exemplu calculat pe un rand adevarat", () => {
    const column = { list: "products", formula: "cost / curs_usd", digits: 2 };
    const rows = [{ name: "Fara cost", avg_cost: null }, { name: "Laptop", avg_cost: "7000.00" }];
    expect(example(column, rows, { USD: "17.5" })).toEqual({ name: "Laptop", parts: ["Cost unitar 7.000,00", "Curs USD 17,50"], result: "400,00" });
    expect(example(column, rows, {})).toBeNull();
    expect(example({ ...column, formula: "cost /" }, rows, { USD: "17.5" })).toBeNull();
  });

  it("modelele sunt formule corecte si isi aleg singure cand se vad", () => {
    for (const list of ["products", "partners"]) {
      for (const template of TEMPLATES[list]) {
        expect(compile(template.formula, variablesFor(list).map((v) => v.name)).error).toBeUndefined();
        expect(showProblem({ list, formula: template.formula, show: suggestShow(template.formula, list) })).toBe("");
      }
    }
    expect(TEMPLATES.products.map((t) => t.title)).toContain("Cost în dolari");
  });

  it("muta o coloana mai sus sau mai jos printre cele din aceeasi lista", () => {
    const columns = [{ id: "a", list: "products" }, { id: "p", list: "partners" }, { id: "b", list: "products" }, { id: "c", list: "products" }];
    expect(moveColumn(columns, "b", -1).map((c) => c.id)).toEqual(["b", "p", "a", "c"]);
    expect(moveColumn(columns, "b", 1).map((c) => c.id)).toEqual(["a", "p", "c", "b"]);
    expect(moveColumn(columns, "a", -1).map((c) => c.id)).toEqual(["a", "p", "b", "c"]);
    expect(moveColumn(columns, "p", 1).map((c) => c.id)).toEqual(["a", "p", "b", "c"]);
  });

  it("costul din 1C cere dreptul de a vedea costul", () => {
    const saved = [{ id: "a1", list: "products", title: "Cost 1C", formula: "cost_1c * 2", show: "onec", digits: 2 }];
    expect(columnsFor(saved, "products", { withCost: false, rates: {} })).toEqual([]);
    expect(columnsFor(saved, "products", { withCost: true, rates: {} }).length).toBe(1);
  });
});

describe("cursurile dilerilor in formule", () => {
  it("o formula cu cursul unui diler e valabila si calculeaza cu ultimul lui curs", async () => {
    const { columnsFor: build, readable: read, setDealerRates, variablesFor: all } = await import("./columns.js");
    const saved = [{ id: "d1", list: "products", title: "Cost la Alfa", formula: "cost / curs_alfa_usd", show: "cost", digits: 2 }];
    // Inainte ca lista dilerilor sa vina de la server formula ramane valabila; fara curs coloana e goala.
    const [column] = build(saved, "products", { withCost: true, rates: {} });
    expect(column.usesRates).toBe(true);
    expect(column.value({ avg_cost: "176" })).toBe(null);
    const [filled] = build(saved, "products", { withCost: true, rates: { USD_ALFA: "17.6" } });
    expect(filled.value({ avg_cost: "176" })).toBe(10);
    expect(read("cost / curs_alfa_usd", "products")).toContain("Curs Alfa USD");
    // Dupa incarcare dilerii apar in lista valorilor, cu numele lor.
    expect(all("products").some((v) => v.name === "curs_alfa_usd")).toBe(false);
    setDealerRates([{ label: "Alfa", name: "curs_alfa_usd", code: "USD_ALFA", currency: "USD" }]);
    expect(all("products").find((v) => v.name === "curs_alfa_usd").label).toBe("Curs Alfa USD");
    setDealerRates([]);
  });
});
