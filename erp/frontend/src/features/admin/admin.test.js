import { describe, expect, it } from "vitest";
import { alertCount } from "./Health.jsx";
import { journalCsv, journalLine } from "./Journals.jsx";
import { syncLabel } from "../../layout/StatusBar.jsx";

const SOURCES = { change: "Modificări", count: "Inventariere" };
const row = (extra) => ({ id: "change-1", time: "2026-11-17T08:00:00Z", kind: "change", user: "sef", device: "", ip: null, object: "Produs: Laptop", text: "A modificat", changes: {}, ok: true, ...extra });

describe("jurnalul de operatiuni", () => {
  it("scrie modificarile camp cu camp in randul exportat", () => {
    const line = journalLine(row({ changes: { nume: ["Laptop", "Laptop 15"] } }), SOURCES);
    expect(line.slice(1)).toEqual(["Modificări", "sef", "", "Produs: Laptop", "A modificat | nume: Laptop → Laptop 15"]);
  });

  it("arata denumirea aparatului, altfel adresa", () => {
    expect(journalLine(row({ device: "Casa 1", ip: "10.0.0.7" }), SOURCES)[3]).toBe("Casa 1");
    expect(journalLine(row({ ip: "10.0.0.7" }), SOURCES)[3]).toBe("10.0.0.7");
  });

  it("exporta un fisier pe care Excel il deschide corect", () => {
    const csv = journalCsv([row({ object: 'Produs: Monitor 24"' })], SOURCES);
    expect(csv.charCodeAt(0)).toBe(0xfeff);
    expect(csv.split("\r\n")).toHaveLength(2);
    expect(csv).toContain('"Produs: Monitor 24"""');
  });
});

describe("exportul jurnalului", () => {
  it("nu lasa un nume de utilizator sa devina formula in Excel", () => {
    const csv = journalCsv([row({ user: "=cmd|' /C calc'!A0", object: "-1+2", text: "@SUM(A1)" })], SOURCES);
    expect(csv).toContain(`"'=cmd|' /C calc'!A0"`);
    expect(csv).toContain(`"'-1+2"`);
    expect(csv).toContain(`"'@SUM(A1)"`);
    expect(csv).toContain('"Modificări"');
  });
});

describe("starea sistemului", () => {
  it("numara doar ce cere atentie", () => {
    expect(alertCount([{ state: "ok" }, { state: "off" }, { state: "warn" }, { state: "bad" }])).toBe(2);
    expect(alertCount(undefined)).toBe(0);
  });
});

describe("bara de stare", () => {
  it("spune pe ce baza 1C lucreaza agentul", () => {
    const label = syncLabel({ running: true, base: "Copie de test" });
    expect(label).toEqual({ tone: "busy", text: "1C: se sincronizează… · baza: Copie de test" });
  });
});

describe("fereastra Administrare", () => {
  it("tine fiecare sectiune o singura data", async () => {
    const { ADMIN_SECTIONS } = await import("./AdminHub.jsx");
    const codes = ADMIN_SECTIONS.flatMap((section) => section.items.map((item) => item.code));
    expect(codes).toEqual(["health", "maib", "efactura", "onec", "users", "rights", "devices", "rules", "journal", "traffic", "server"]);
    expect(new Set(codes).size).toBe(codes.length);
  });

  it("deschide starea sistemului cand sectiunea ceruta nu exista", async () => {
    const { adminSection } = await import("./AdminHub.jsx");
    expect(adminSection("users").title).toBe("Utilizatori");
    expect(adminSection("ceva").code).toBe("health");
    expect(adminSection(undefined).code).toBe("health");
  });
});

describe("importul din fisier", () => {
  it("nu se poate porni cat timp fisierul are greseli sau nu aduce nimic", async () => {
    const { importVerdict } = await import("../desk/Exchange.jsx");
    expect(importVerdict(null).ready).toBe(false);
    expect(importVerdict({ new: 3, changed: 1, same: 0, error: 2 })).toEqual({ ready: false, text: expect.stringContaining("2 rânduri au greșeli") });
    expect(importVerdict({ new: 0, changed: 0, same: 4, error: 0 }).ready).toBe(false);
  });

  it("spune cate randuri va scrie", async () => {
    const { importVerdict } = await import("../desk/Exchange.jsx");
    expect(importVerdict({ new: 3, changed: 1, same: 5, error: 0 })).toEqual({ ready: true, text: "Se vor adăuga 3 și se vor schimba 1. 5 rămân la fel." });
  });
});

describe("starea sistemului duce la locul unde se repara", () => {
  it("trimite fiecare rand la sectiunea lui", async () => {
    const { fixPlace } = await import("./Health.jsx");
    expect(fixPlace("backup")).toEqual(["server"]);
    expect(fixPlace("disk:C:\\ERP")).toEqual(["server"]);
    expect(fixPlace("certificate")).toEqual(["devices"]);
    expect(fixPlace("logins")).toEqual(["journal", { kind: "login" }]);
    expect(fixPlace("rates")).toBeNull();
  });
});

describe("setari afisare", () => {
  it("gaseste o setare dupa nume, dupa grupa sau dupa o alegere", async () => {
    const { findOptions } = await import("./DisplaySettings.jsx");
    expect(findOptions("font").map(([, key]) => key)).toEqual(["font"]);
    expect(findOptions("contrast").map(([, key]) => key)).toEqual(["theme"]);
    expect(findOptions("sunet").map(([, key]) => key)).toEqual(["scansound", "bellsound", "bellevery"]);
    expect(findOptions("  ")).toEqual([]);
    expect(findOptions("xyz")).toEqual([]);
  });

  it("fiecare optiune de afisare are un loc in fereastra", async () => {
    const { GROUPS } = await import("./DisplaySettings.jsx");
    const { OPTIONS } = await import("../../lib/display.js");
    const placed = GROUPS.flatMap((group) => group.options.map(([key]) => key));
    expect([...placed].sort()).toEqual(Object.keys(OPTIONS).sort());
    expect(new Set(placed).size).toBe(placed.length);
  });

  it("muta un rand fara sa-l scoata din lista", async () => {
    const { moved } = await import("./DisplaySettings.jsx");
    expect(moved(["a", "b", "c"], 0, 1)).toEqual(["b", "a", "c"]);
    expect(moved(["a", "b", "c"], 0, -1)).toEqual(["a", "b", "c"]);
    expect(moved(["a", "b", "c"], 2, 1)).toEqual(["a", "b", "c"]);
  });
});

describe("ordinea verificărilor sistemului", () => {
  it("pune sus ce nu merge și jos ce nu se folosește", async () => {
    const { bySeverity } = await import("./Health.jsx");
    const rows = [{ code: "a", state: "off" }, { code: "b", state: "ok" }, { code: "c", state: "bad" }, { code: "d", state: "warn" }];
    expect(bySeverity(rows).map((row) => row.code)).toEqual(["c", "d", "b", "a"]);
  });
});
