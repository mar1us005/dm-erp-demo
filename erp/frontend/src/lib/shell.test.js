import { describe, expect, it } from "vitest";
import { shellFor } from "./shell.js";

describe("ce ecran se deschide după conectare", () => {
  it("cât nu se știe cine e utilizatorul, nu se deschide nimic greu", () => {
    expect(shellFor(null, false)).toBe("loading");
    expect(shellFor(null, true)).toBe("loading");
  });

  it("depozitarul ajunge direct la scaner, fără spațiul de lucru", () => {
    expect(shellFor({ role: "storekeeper", scans: true }, false)).toBe("scan");
  });

  it("ceilalți lucrează în aplicația întreagă, iar #scan deschide scanerul doar cui îl are", () => {
    expect(shellFor({ role: "admin", scans: true }, false)).toBe("work");
    expect(shellFor({ role: "admin", scans: true }, true)).toBe("scan");
    expect(shellFor({ role: "seller", scans: false }, true)).toBe("work");
  });

  it("dacă nu s-a putut afla rolul, se deschide aplicația, ca până acum", () => {
    expect(shellFor({}, false)).toBe("work");
  });
});
