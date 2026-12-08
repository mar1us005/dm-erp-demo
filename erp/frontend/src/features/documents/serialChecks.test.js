import { describe, expect, it } from "vitest";
import { checkSerials, serialLines, serialShape, serialStates } from "./serialChecks.js";

const texts = (result, level) => result.issues.filter((i) => i.level === level).map((i) => i.text);

describe("forma seriei", () => {
  it("litere, cifre si restul", () => {
    expect(serialShape("SN12-ab")).toBe("AA99-AA");
    expect(serialShape("Я7")).toBe("A9");
  });
});

describe("verificarea seriilor unui rand", () => {
  it("nu pot fi mai multe decat produse", () => {
    const result = checkSerials({ text: "SN0001 SN0002 SN0003", qty: 2 });
    expect(result.state).toBe("error");
    expect(texts(result, "error")).toEqual(["Sunt 3 serii pentru 2 buc.: 1 în plus."]);
  });

  it("spune cate mai lipsesc, fara sa fie eroare", () => {
    const result = checkSerials({ text: "SN0001", qty: 3 });
    expect(result.state).toBe("open");
    expect(texts(result, "info")).toEqual(["Mai lipsesc 2 serii."]);
  });

  it("gaseste seriile repetate, si cu litere mari sau mici", () => {
    expect(texts(checkSerials({ text: "SN0001\nsn0001\nSN0002", qty: 3 }), "error")).toEqual(["Se repetă: SN0001."]);
  });

  it("gaseste seriile puse si pe alt rand", () => {
    expect(texts(checkSerials({ text: "SN0001", qty: 1, others: ["sn0001"] }), "error")).toEqual(["Sunt și pe alt rând al documentului: SN0001."]);
  });

  it("vede seria care arata altfel decat restul", () => {
    const result = checkSerials({ text: "SN0001 SN0002 SN0003 X9", qty: 4 });
    expect(texts(result, "warn")).toContain("Arată altfel decât restul: X9.");
    expect(result.state).toBe("warn");
  });

  it("nu semnaleaza forma cand nu e o majoritate clara", () => {
    expect(texts(checkSerials({ text: "SN0001 X90001", qty: 2 }), "warn")).toEqual([]);
  });

  it("vede codul produsului scanat in loc de serie si literele amestecate", () => {
    const result = checkSerials({ text: "PRO.000050 SN00С1", qty: 2, product: { code: "PRO.000050", barcode: "" } });
    expect(texts(result, "error")).toEqual(["PRO.000050 este codul produsului, nu o serie."]);
    expect(texts(result, "warn")).toContain("Litere chirilice amestecate cu latine: SN00С1.");
  });

  it("foloseste ce stie serverul: serii deja avute, alte ciorne, forma de pana acum", () => {
    const known = {
      existing: [{ number: "SN0001", same_product: true }, { number: "SN0002", same_product: false, product_name: "Monitor" }],
      pending: [{ number: "SN0003" }], shapes: [{ shape: "9999999", count: 12 }],
    };
    const result = checkSerials({ text: "SN0001 SN0002 SN0003", qty: 3, known });
    expect(texts(result, "error")).toEqual(["Au mai fost în evidență la acest produs: SN0001."]);
    expect(texts(result, "warn")).toEqual([
      "Există deja la alt produs: SN0002 (Monitor).", "Sunt deja pe altă ciornă: SN0003.",
      "Până acum seriile acestui produs arătau ca „9999999”; cele de acum arată ca „AA9999”.",
    ]);
  });

  it("totul in regula cand numarul se potriveste si nu e nimic de semnalat", () => {
    expect(checkSerials({ text: "SN0001 SN0002", qty: 2, known: { existing: [], pending: [], shapes: [{ shape: "AA9999", count: 4 }] } })).toEqual({ count: 2, state: "ok", issues: [] });
  });
});

describe("starea seriilor pe randuri", () => {
  it("numara doar la produsele cu serii si vede repetarea intre randuri", () => {
    const lines = [{ product: 1, qty: "2", serials: "A001 A002" }, { product: 2, qty: "1", serials: "" }, { product: 1, qty: "1", serials: "a001" }];
    const states = serialStates(lines, (line) => line.product === 1);
    expect(states[0]).toEqual({ count: 2, wanted: 2, state: "error" });
    expect(states[1]).toBeNull();
    expect(states[2].state).toBe("error");
  });
});

describe("seriile pe randuri separate", () => {
  it("desparte seriile lipite cu spatii, virgule sau punct-virgula", () => {
    expect(serialLines("SN1 SN2,SN3;  SN4")).toBe("SN1\nSN2\nSN3\nSN4");
  });

  it("pastreaza randul nou de la sfarsit si nu lasa randuri goale", () => {
    expect(serialLines("SN1\n\nSN2\n")).toBe("SN1\nSN2\n");
    expect(serialLines(" SN1")).toBe("SN1");
  });
});
