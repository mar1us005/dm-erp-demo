import { describe, expect, it } from "vitest";
import { ancestors, matching } from "./Tree.jsx";

const groups = [
  { id: 1, name: "Componente", parent: null },
  { id: 2, name: "MB", parent: 1 },
  { id: 3, name: "LGA 1700", parent: 2 },
  { id: 4, name: "Periferice", parent: null },
  { id: 5, name: "Monitor", parent: 4 },
];

describe("arborele de grupe", () => {
  it("cautarea arata grupa gasita cu toata calea ei", () => {
    expect([...matching(groups, "1700")].sort()).toEqual([1, 2, 3]);
    expect([...matching(groups, "monit")].sort()).toEqual([4, 5]);
    expect(matching(groups, "")).toBeNull();
  });

  it("gaseste parintii unei grupe ca sa fie deschisi", () => {
    expect(ancestors(groups, 3)).toEqual([2, 1]);
    expect(ancestors(groups, 1)).toEqual([]);
  });
});
