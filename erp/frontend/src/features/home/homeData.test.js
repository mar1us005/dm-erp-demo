import { describe, expect, it } from "vitest";
import { change, flatten, mergeTodo } from "./homeData.js";

describe("mergeTodo", () => {
  it("pune intai urgentele si pastreaza suma", () => {
    const items = mergeTodo(
      [{ key: "drafts", tone: "info", text: "2 documente în ciornă" }, { key: "overdue", tone: "danger", text: "1 factură", amount: "100.00", action: "journal" }],
      [{ tone: "good", text: "Copia de siguranță e în regulă" }],
    );
    expect(items.map((i) => i.tone)).toEqual(["danger", "info", "good"]);
    expect(items[0].amount).toBe("100.00");
  });

  it("spune ca nu e nimic de rezolvat cand totul e bine", () => {
    const items = mergeTodo([], [{ tone: "good", text: "Nimic de rezolvat" }]);
    expect(items).toEqual([{ tone: "good", text: "Nimic de rezolvat" }]);
  });
});

describe("change", () => {
  it("calculeaza procentul fata de luna trecuta", () => {
    expect(change("150", "100")).toBe(50);
    expect(change("50", "100")).toBe(-50);
  });

  it("nu compara cu zero", () => {
    expect(change("100", "0")).toBeNull();
  });
});

describe("flatten", () => {
  it("pastreaza ordinea grupelor", () => {
    const rows = flatten({ documents: [{ id: 3 }], products: [{ id: 1 }, { id: 2 }], partners: [] });
    expect(rows.map((r) => `${r.group}-${r.item.id}`)).toEqual(["products-1", "products-2", "documents-3"]);
  });
});

describe("cifra care urcă", () => {
  it("pornește de la început, ajunge exact la țintă și trece repede de jumătate", async () => {
    const { countFrame } = await import("./homeData.js");
    expect(countFrame(0, 1000, 0)).toBe(0);
    expect(countFrame(0, 1000, 1)).toBe(1000);
    expect(countFrame(0, 1000, 0.5)).toBeGreaterThan(800);
    expect(countFrame(500, 100, 2)).toBe(100);
  });
});

describe("comenzile găsite cu Caută", () => {
  const run = () => {};
  const menus = [
    { title: "Fișier", items: [{ title: "Pagina de start", keys: "Alt+H", run }, { separator: true }, { title: "Documente recente", items: [{ title: "Factura 12", run }] }] },
    { title: "Rapoarte", items: [{ heading: "Marfă" }, { title: "Vechimea stocului", run }, { heading: "Bani" }, { title: "Diferențe de curs", run }] },
    { title: "Ferestre", items: [{ title: "Produse", run }] },
  ];

  it("iau comenzile din meniuri cu calea lor, fără Ferestre", async () => {
    const { menuCommands } = await import("./homeData.js");
    const commands = menuCommands(menus);
    expect(commands.map((c) => `${c.path}: ${c.title}`)).toEqual([
      "Fișier: Pagina de start", "Fișier → Documente recente: Factura 12", "Rapoarte → Marfă: Vechimea stocului", "Rapoarte → Bani: Diferențe de curs",
    ]);
    expect(commands[0].keys).toBe("Alt+H");
  });

  it("găsesc după cuvinte, fără diacritice", async () => {
    const { matchCommands, menuCommands } = await import("./homeData.js");
    const commands = menuCommands(menus);
    expect(matchCommands(commands, "vechime").map((c) => c.title)).toEqual(["Vechimea stocului"]);
    expect(matchCommands(commands, "diferente curs").map((c) => c.title)).toEqual(["Diferențe de curs"]);
    expect(matchCommands(commands, "marfa").map((c) => c.title)).toEqual(["Vechimea stocului"]);
    expect(matchCommands(commands, "")).toEqual([]);
  });
});
