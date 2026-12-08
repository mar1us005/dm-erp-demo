import { describe, expect, it } from "vitest";
import { addSerial, averagePrice, costsBody, costsFrom, hasCosts, pastedPairs, plusAll, prefill } from "./serialCosts.js";

describe("costul pe serii", () => {
  it("citește costurile venite de la server, pereche cu seriile", () => {
    expect(costsFrom(["A1", "A2"], ["1500.0000", null])).toEqual({ A1: "1500" });
    expect(costsFrom(["A1"], undefined)).toEqual({});
  });

  it("trimite câte un cost pentru fiecare serie, gol = fără cost", () => {
    expect(costsBody("A1\nA2\nA3", { A1: "1500", A3: "" })).toEqual(["1500", null, null]);
  });

  it("nu trimite nimic când nicio serie nu are cost", () => {
    expect(costsBody("A1\nA2", {})).toBeUndefined();
    expect(hasCosts("A1", { A1: "" })).toBe(false);
    expect(hasCosts("A1", { A1: "0" })).toBe(true);
  });

  it("prețul rândului devine media, seriile fără cost iau prețul de acum", () => {
    expect(averagePrice("A1\nA2\nA3", { A1: "1500", A3: "2500" }, "1000")).toBe("1666.6667");
    expect(averagePrice("A1\nA2", {}, "700")).toBe("700");
  });

  it("pornirea costului pe serie pune prețul rândului pe fiecare serie", () => {
    expect(prefill("A1\nA2", { A2: "900" }, "1000")).toEqual({ A1: "1000", A2: "900" });
  });

  it("citește două coloane lipite din Excel: serie și cost", () => {
    expect(pastedPairs("sn1\t1 500,50\nSN2\t900\n\nSN3")).toEqual([["SN1", "1500.50"], ["SN2", "900"], ["SN3", ""]]);
  });

  it("textul fără coloane nu e pereche", () => {
    expect(pastedPairs("SN1\nSN2")).toBeNull();
  });

  it("o serie scanată din nou nu se dublează", () => {
    expect(addSerial("A1\nA2", "a2")).toEqual({ serials: "A1\nA2", index: 1 });
    expect(addSerial("A1", "B7")).toEqual({ serials: "A1\nB7", index: 1 });
    expect(addSerial("", "B7")).toEqual({ serials: "B7", index: 0 });
  });

  it("adaugă sau scade o sumă din costul de acum al fiecărei serii", () => {
    expect(plusAll("A1\nA2\nA3", { A1: "1000", A2: "1500" }, "-200")).toEqual({ A1: "800", A2: "1300" });
    expect(plusAll("A1", { A1: "100" }, "-300")).toEqual({ A1: "0" });
  });
});
