import { describe, expect, it } from "vitest";
import { heatLevels, linePoints, niceMax, pathOf, shares, shortMoney } from "./chartMath.js";

describe("calculele graficelor", () => {
  it("scrie sumele pe scurt", () => {
    expect(shortMoney(950)).toBe("950");
    expect(shortMoney(1500)).toBe("1,5 mii");
    expect(shortMoney(12500)).toBe("12,5 mii");
    expect(shortMoney(250000)).toBe("250 mii");
    expect(shortMoney(1250000)).toBe("1,3 mil");
    expect(shortMoney(-2000)).toBe("-2 mii");
  });

  it("rotunjește capătul axei în sus", () => {
    expect(niceMax(16935)).toBe(20000);
    expect(niceMax(230)).toBe(250);
    expect(niceMax(0)).toBe(1);
  });

  it("pune punctele liniei de jos în sus", () => {
    const points = linePoints([0, 50, 100], { width: 200, height: 100, count: 3, max: 100 });
    expect(points).toEqual([[0, 100], [100, 50], [200, 0]]);
    expect(pathOf(points)).toBe("M0.0,100.0 L100.0,50.0 L200.0,0.0");
  });

  it("împarte harta în patru trepte, iar zilele fără vânzări rămân goale", () => {
    const levels = heatLevels([[0, 10, 20], [30, 40, 0]]);
    expect(levels).toEqual([[0, 1, 2], [3, 4, 0]]);
  });

  it("dă procentele fiecărei părți", () => {
    expect(shares([{ value: "30" }, { value: "70" }, { value: "0" }]).map((row) => row.share)).toEqual([30, 70, 0]);
  });
});
