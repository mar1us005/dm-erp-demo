import { describe, expect, it } from "vitest";
import { byCategory } from "./AutoGroupDialog.jsx";

describe("byCategory", () => {
  it("aduna subcategoriile sub categoria lor si le ordoneaza dupa marime", () => {
    const items = [
      { path: ["Periferice", "Mouse"], count: 3 },
      { path: ["Calculatoare", "PC"], count: 10 },
      { path: ["Periferice", "Monitoare"], count: 9 },
    ];
    const result = byCategory(items);
    expect(result.map((c) => [c.name, c.count])).toEqual([["Periferice", 12], ["Calculatoare", 10]]);
    expect(result[0].items.map((i) => i.index)).toEqual([0, 2]);
  });
});
