import { describe, expect, it } from "vitest";
import { buildSignals } from "./signals.js";

const texts = (signals) => signals.map((s) => `${s.tone}:${s.text}`);

describe("buildSignals", () => {
  it("spune că nu e nimic de rezolvat când datele sunt curate", () => {
    expect(texts(buildSignals({ drafts: 0 }))).toEqual(["good:Nimic de rezolvat"]);
  });

  it("pune urgențele primele și folosește singularul corect", () => {
    const signals = buildSignals({
      drafts: 2,
      outgoing: [{ label: "Trimisă, așteaptă semnarea în portal" }, { refused: true, label: "Respinsă" }],
      backup: { ok: true, stale: false },
    });
    expect(texts(signals)).toEqual([
      "danger:1 factură respinsă de cumpărător",
      "warn:1 factură de semnat în e-Factura",
      "info:2 documente în ciornă",
      "good:Copia de siguranță e în regulă",
    ]);
  });

  it("numără facturile primite fără intrare și starea 1C", () => {
    const signals = buildSignals({
      incoming: [{ receipt: null }, { receipt: 5 }, { receipt: null }, { receipt: null, cost_of: 7 }],
      sync: { counts: { error: 1, pending: 3 } },
    });
    expect(texts(signals)).toEqual([
      "danger:1 eroare la sincronizarea cu 1C",
      "info:2 facturi primite fără intrare în stoc",
      "info:3 înregistrări de trimis în 1C",
    ]);
  });

  it("avertizează când copia de siguranță e veche", () => {
    expect(texts(buildSignals({ backup: { ok: true, stale: true } }))).toEqual(["danger:Copia de siguranță lipsește sau e veche"]);
  });

  it("ignoră zonele pe care rolul nu le vede", () => {
    expect(buildSignals({}).length).toBe(1);
  });
});
