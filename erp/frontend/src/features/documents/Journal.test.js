import { describe, expect, it } from "vitest";
import { CLIENT_TABS, GENERAL_TABS, bulkActions, docTime, journalActions, newDocumentItems, pickRows, selectionActions } from "./Journal.jsx";

describe("jurnale", () => {
  it("jurnalul pe clienti are filele din TN, cu banca separata de casa", () => {
    const tab = (code) => CLIENT_TABS.find(([key]) => key === code)[2];
    expect(CLIENT_TABS[0][2]).toEqual({ with_partner: "1" });
    expect(tab("cash_in")).toEqual({ doc_type: "cash_in", money_kind: "cash" });
    expect(tab("bank_in")).toEqual({ doc_type: "cash_in", money_kind: "bank" });
    expect(tab("returns").doc_types).toBe("client_return,vendor_return");
  });
  it("jurnalul general e pe domenii si incepe cu Toate", () => {
    expect(GENERAL_TABS.map(([, title]) => title)).toEqual(["Toate", "Cumpărători", "Furnizori", "Depozit", "Casă și bancă"]);
  });
  it("ora vine de la inregistrare, altfel de la creare", () => {
    expect(docTime({ posted_at: "2026-11-10T09:05:00", created_at: "2026-11-10T08:00:00" })).toMatch(/09:05/);
    expect(docTime({ created_at: "2026-11-10T08:00:00" })).toMatch(/08:00/);
    expect(docTime({})).toBe("");
  });
  const labels = (items) => items.filter((item) => item !== "-" && !item.disabled).map((item) => item.label);
  const OFFER = { code: "offer", derives: [{ code: "proforma", title: "Cont de plată" }, { code: "reservation", title: "Rezervare" }, { code: "invoice", title: "Factură" }] };
  const INVOICE = { code: "invoice", derives: [{ code: "client_return", title: "Retur de la client" }] };

  it("meniul de clic dreapta: ciorna se inregistreaza, se copiaza si se sterge, fara documente pe baza ei", () => {
    expect(labels(journalActions({ doc_type: "offer", status: "draft" }, OFFER, {}))).toEqual(["Deschide", "Înregistrează", "Copiază", "Tipărește", "Șterge"]);
  });
  it("meniul de clic dreapta: din oferta inregistrata se creeaza contul, rezervarea si factura", () => {
    const made = [];
    const items = journalActions({ doc_type: "offer", status: "posted", partner: 3 }, OFFER, { derive: (code) => made.push(code), filterPartner: () => {} });
    expect(labels(items)).toEqual(["Deschide", "Anulează înregistrarea", "Creează: Cont de plată", "Creează: Rezervare", "Creează: Factură", "Copiază",
      "Tipărește", "Fișa partenerului", "Doar acest partener"]);
    items.find((item) => item.label === "Creează: Factură").onSelect();
    expect(made).toEqual(["invoice"]);
  });
  it("meniul de clic dreapta: documentul platit sau automat nu se anuleaza", () => {
    const off = (doc) => journalActions({ doc_type: "offer", ...doc }, OFFER, {}).find((item) => item.label === "Anulează înregistrarea").disabled;
    expect(off({ status: "posted", paid: true })).toBe(true);
    expect(off({ status: "posted", is_auto: true })).toBe(true);
    expect(off({ status: "posted" })).toBe(false);
  });
  it("meniul de clic dreapta: factura neplatita se incaseaza, se trimite la e-Factura si are certificat de garantie", () => {
    const invoice = { doc_type: "invoice", status: "posted", partner: 3, source: 9, efactura: { active: false } };
    expect(labels(journalActions(invoice, INVOICE, {}))).toEqual(["Deschide", "Anulează înregistrarea", "Creează: Retur de la client", "Copiază",
      "Marchează plătită", "Trimite la e-Factura", "Tipărește", "Certificat de garanție", "Fișa partenerului", "Documentul de bază"]);
    const paid = labels(journalActions({ ...invoice, paid: true, efactura: { active: true } }, INVOICE, {}));
    expect(paid).toContain("Anulează plata");
    expect(paid).not.toContain("Marchează plătită");
    expect(paid).not.toContain("Trimite la e-Factura");
  });
  it("meniul de clic dreapta: intrarea de marfa se plateste furnizorului; returul si documentul automat nu se copiaza", () => {
    expect(labels(journalActions({ doc_type: "receipt", status: "posted", partner: 5 }, { code: "receipt", derives: [] }, {}))).toContain("Plătește furnizorul");
    expect(labels(journalActions({ doc_type: "client_return", status: "posted" }, { code: "client_return", needs_source: true, derives: [] }, {}))).not.toContain("Copiază");
    expect(labels(journalActions({ doc_type: "cash_in", status: "posted", is_auto: true }, { code: "cash_in", derives: [] }, {}))).not.toContain("Copiază");
  });
  it("butonul Nou: doar documentele pe care rolul le poate crea, fara cele care pornesc din alt document", () => {
    const types = [
      { code: "invoice", new_title: "Factură nouă" }, { code: "client_return", new_title: "Retur nou", needs_source: true },
      { code: "receipt", new_title: "Intrare nouă" }, { code: "cash_in", new_title: "Încasare nouă" },
    ];
    const opened = [];
    const items = newDocumentItems(types, { documents: ["invoice", "client_return", "cash_in"] }, (code) => opened.push(code));
    expect(items.map((item) => item.label)).toEqual(["Factură nouă", "Încasare nouă"]);
    items[1].onSelect();
    expect(opened).toEqual(["cash_in"]);
  });
  it("selectia: clic alege un rand, Ctrl adauga sau scoate, Shift alege de la ultimul pana aici", () => {
    const ids = [1, 2, 3, 4, 5];
    expect(pickRows(ids, [1, 2], 1, 4, {})).toEqual({ chosen: [4], anchor: 4 });
    expect(pickRows(ids, [1], 1, 3, { ctrl: true })).toEqual({ chosen: [1, 3], anchor: 3 });
    expect(pickRows(ids, [1, 3], 3, 3, { ctrl: true })).toEqual({ chosen: [1], anchor: 3 });
    expect(pickRows(ids, [2], 2, 5, { shift: true })).toEqual({ chosen: [2, 3, 4, 5], anchor: 2 });
    expect(pickRows(ids, [4], 4, 2, { shift: true })).toEqual({ chosen: [2, 3, 4], anchor: 4 });
  });
  it("mai multe documente alese: se inregistreaza ciornele, se anuleaza cele inregistrate, se sterg ciornele", () => {
    const docs = [{ id: 1, status: "draft" }, { id: 2, status: "draft" }, { id: 3, status: "posted" }, { id: 4, status: "posted", paid: true }];
    const done = [];
    const items = bulkActions(docs, { post: (list) => done.push(["post", list.map((d) => d.id)]), unpost: () => {}, print: () => {}, remove: () => {} });
    expect(items.filter((item) => item !== "-").map((item) => item.label)).toEqual(["Înregistrează 2 ciorne", "Anulează înregistrarea la 1", "Tipărește 4", "Șterge 2 ciorne"]);
    items[0].onSelect();
    expect(done).toEqual([["post", [1, 2]]]);
    expect(bulkActions([{ id: 3, status: "posted" }], {}).find((item) => item.label === "Înregistrează 0 ciorne").disabled).toBe(true);
  });
});

describe("bara de sub jurnal", () => {
  const act = { open() {}, post() {}, unpost() {}, remove() {} };
  const draft = { id: 1, status: "draft" };
  const posted = { id: 2, status: "posted" };
  it("arata doar ce se poate face cu documentele alese", () => {
    expect(selectionActions([], act)).toEqual([]);
    expect(selectionActions([draft], act).map((a) => a.label)).toEqual(["Deschide", "Înregistrează", "Șterge"]);
    expect(selectionActions([posted], act).map((a) => a.label)).toEqual(["Deschide", "Anulează înregistrarea"]);
    expect(selectionActions([{ ...posted, paid: true }], act).map((a) => a.label)).toEqual(["Deschide"]);
    expect(selectionActions([{ ...draft, is_auto: true }], act).map((a) => a.label)).toEqual(["Deschide"]);
  });
  it("pe mai multe spune cate atinge fiecare actiune", () => {
    const labels = selectionActions([draft, { id: 3, status: "draft" }, posted], act).map((a) => a.label);
    expect(labels).toEqual(["Înregistrează 2", "Anulează înregistrarea la 1", "Șterge 2"]);
  });
});
