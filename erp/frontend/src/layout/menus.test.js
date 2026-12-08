import { describe, expect, it, vi } from "vitest";
import { buildMenus } from "./menus.js";

const type = (code, title, needsSource = false) => ({ code, title, new_title: `${title} nouă`, needs_source: needsSource });
const TYPES = [
  type("invoice", "Factură"), type("reservation", "Rezervare"), type("client_return", "Retur client", true),
  type("receipt", "Intrare"), type("vendor_return", "Retur furnizor", true), type("transfer", "Transfer"),
  type("inventory", "Inventariere"), type("cash_in", "Încasare"), type("cash_out", "Plată"),
  type("money_move", "Mutare"), type("payment_order", "Ordin"),
];

const ALL = { documents: TYPES.map((item) => item.code), areas: ["products", "partners", "treasury", "efactura", "incoming", "sync1c", "admin"], sees_all: true };

function menus(overrides = {}) {
  const actions = new Proxy({}, { get: (target, name) => (target[name] ??= vi.fn()) });
  const openDocument = vi.fn();
  const built = buildMenus({ types: TYPES, windows: [], actions, openDocument, closeAll: vi.fn(), activate: vi.fn(), access: ALL, ...overrides });
  return { built, actions, openDocument };
}

const titles = (built) => built.map((menu) => menu.title);
const find = (built, name) => built.find((menu) => menu.title === name);
const labels = (menu) => menu.items.filter((item) => item.title).map((item) => item.title);
const deep = (menu) => menu.items.flatMap((item) => (item.items ? item.items : item.title ? [item] : []));
const deepLabels = (menu) => deep(menu).map((item) => item.title);
const headings = (menu) => menu.items.filter((item) => item.heading).map((item) => item.heading);

describe("meniul principal, in ordinea din TN", () => {
  it("are meniurile TN", () => {
    expect(titles(menus().built)).toEqual(["Fișier", "Nomenclatoare", "Documente", "Jurnale", "Rapoarte", "Service", "Ferestre", "Ajutor"]);
  });

  it("grupeaza documentele noi pe domenii", () => {
    expect(headings(find(menus().built, "Documente"))).toEqual(["Cumpărători", "Furnizori", "Depozit", "Casă și bancă"]);
  });

  it("nu ofera document nou pentru ce se creeaza dintr-un alt document", () => {
    const documents = labels(find(menus().built, "Documente"));
    expect(documents).not.toContain("Retur client nouă");
    expect(deepLabels(find(menus().built, "Jurnale"))).toContain("Retururi de la clienți");
  });

  it("deschide documentul si jurnalul alese", () => {
    const { built, actions, openDocument } = menus();
    find(built, "Documente").items.find((item) => item.title === "Factură nouă").run();
    deep(find(built, "Jurnale")).find((item) => item.title === "Facturi").run();
    expect(openDocument).toHaveBeenCalledWith("invoice");
    expect(actions.journal).toHaveBeenCalledWith("invoice", "Jurnal: Facturi");
  });

  it("incepe jurnalele cu jurnalul general", () => {
    expect(deepLabels(find(menus().built, "Jurnale"))[0]).toBe("Jurnal general");
  });

  it("nu repeta o comanda in doua meniuri", () => {
    const all = menus().built.filter((menu) => menu.title !== "Ferestre").flatMap(labels);
    expect(new Set(all).size).toBe(all.length);
  });

  it("tine in Service doar lucrul zilnic cu banca, 1C si e-Factura", () => {
    const service = find(menus().built, "Service");
    expect(labels(service)).toEqual(["Stare și sarcini", "Bancă", "e-Factura", "Sincronizare 1C"]);
  });

  it("tine Fisier scurt: start, cautare, firma, date, administrare; ce e personal sta la clic pe nume", () => {
    expect(labels(find(menus().built, "Fișier"))).toEqual([
      "Pagina de start", "Caută",
      "Data de lucru", "Firma mea", "Import și export", "Administrare",
    ]);
    expect(headings(find(menus().built, "Fișier"))).toEqual([]);
  });

  it("are meniul Ajutor cu versiunea, noutatile si instalatorul pentru calculatoare", () => {
    expect(labels(find(menus().built, "Ajutor"))).toEqual(["Versiune", "Ce e nou", "Instalează DM pe un calculator"]);
    expect(titles(menus().built).at(-1)).toBe("Ajutor");
  });

  it("arata data de lucru aleasa langa comanda", () => {
    const item = find(menus({ workDay: "2026-11-14" }).built, "Fișier").items.find((entry) => entry.title === "Data de lucru");
    expect(item.note).toBe("14.11.2026");
  });

  it("strange documentele recente intr-un submeniu si le redeschide", () => {
    const recent = [1, 2, 3].map((id) => ({ docId: id, docType: "invoice", title: `FAC-00000${id}` }));
    const { built, openDocument } = menus({ recent });
    const item = find(built, "Fișier").items.find((entry) => entry.title === "Documente recente");
    expect(item.items.map((entry) => entry.title)).toEqual(["FAC-000001", "FAC-000002", "FAC-000003"]);
    item.items[1].run();
    expect(openDocument).toHaveBeenCalledWith("invoice", 2);
    expect(labels(find(menus().built, "Fișier"))).not.toContain("Documente recente");
  });

  it("deschide Firma mea si Administrare din Fisier", () => {
    const { built, actions } = menus();
    find(built, "Fișier").items.find((item) => item.title === "Administrare").run();
    find(built, "Fișier").items.find((item) => item.title === "Firma mea").run();
    expect(actions.admin).toHaveBeenCalledWith();
    expect(actions.company).toHaveBeenCalledWith();
  });

  it("ascunde Administrare si data de lucru de cine nu e administrator", () => {
    const access = { ...ALL, areas: ALL.areas.filter((area) => area !== "admin") };
    const file = labels(find(menus({ access }).built, "Fișier"));
    expect(file).not.toContain("Administrare");
    expect(file).not.toContain("Data de lucru");
  });

  it("aduna scanarea intr-o singura comanda, cu numarul documentelor care asteapta", () => {
    const { built, actions } = menus({ access: { ...ALL, scans: true }, scanCount: 3 });
    const scan = find(built, "Documente").items.at(-1);
    expect(scan).toMatchObject({ title: "Depozit: scanare", note: "3 de scanat" });
    scan.run();
    expect(actions.scanQueue).toHaveBeenCalled();
    expect(labels(find(menus().built, "Documente"))).not.toContain("Depozit: scanare");
  });

  it("are toate nomenclatoarele, pe grupe", () => {
    const lists = find(menus().built, "Nomenclatoare");
    expect(headings(lists)).toEqual([]);
    expect(lists.items.map((item) => (item.separator ? "-" : item.title))).toEqual([
      "Produse", "Prețuri și grile", "Coduri de furnizor", "-", "Agenți", "Contracte", "-", "Bani", "Liste din 1C",
    ]);
    expect(lists.items.filter((item) => item.title).every((item) => item.icon)).toBe(true);
    expect(labels(find(menus().built, "Rapoarte"))).toContain("De comandat");
  });

  it("deschide listele de referinta pe fila ceruta", () => {
    const { built, actions } = menus();
    find(built, "Nomenclatoare").items.find((item) => item.title === "Liste din 1C").run();
    expect(actions.lists).toHaveBeenCalledWith("units");
  });

  it("nu pierde un tip nou de document", () => {
    const { built } = menus({ types: [...TYPES, type("waybill", "Aviz")], access: { ...ALL, documents: [...ALL.documents, "waybill"] } });
    expect(labels(find(built, "Documente"))).toContain("Aviz nouă");
    expect(deepLabels(find(built, "Jurnale"))).toContain("Aviz");
  });

  it("listeaza ferestrele deschise", () => {
    const activate = vi.fn();
    const { built } = menus({ windows: [{ key: "a", title: "Produse" }], activate });
    find(built, "Ferestre").items.find((item) => item.title === "Produse").run();
    expect(activate).toHaveBeenCalledWith("a");
  });

  it("arata vanzatorului doar ce are voie", () => {
    const access = { documents: ["invoice", "reservation", "client_return", "cash_in"], areas: ["partners"], sees_all: false };
    const { built } = menus({ access });
    expect(titles(built)).toEqual(["Fișier", "Nomenclatoare", "Documente", "Jurnale", "Rapoarte", "Ferestre", "Ajutor"]);
    expect(headings(find(built, "Documente"))).toEqual(["Cumpărători", "Casă și bancă"]);
    expect(labels(find(built, "Fișier"))).toEqual(["Pagina de start", "Caută", "Firma mea", "Import și export"]);
    // Acelasi nume „Bani” pentru toti; cine nu lucreaza cu banii deschide doar cursurile valutare.
    expect(labels(find(built, "Nomenclatoare"))).toContain("Bani");
    expect(labels(find(built, "Nomenclatoare"))).not.toContain("Coduri de furnizor");
    expect(labels(find(built, "Rapoarte"))).not.toContain("De comandat");
    expect(labels(find(built, "Rapoarte"))).not.toContain("Fișa contului de bani");
    expect(labels(find(built, "Rapoarte"))).not.toContain("Rentabilitate");
  });

  it("lasa directorul sa vada jurnalele fara documente noi", () => {
    const { built } = menus({ access: { documents: [], areas: [], sees_all: true } });
    expect(titles(built)).not.toContain("Documente");
    expect(deepLabels(find(built, "Jurnale"))).toContain("Facturi");
    expect(labels(find(built, "Fișier"))).not.toContain("Administrare");
  });

  it("spune cand nu e nicio fereastra deschisa", () => {
    expect(find(menus().built, "Ferestre").items).toEqual([{ heading: "Nicio fereastră deschisă" }]);
  });

  it("pune documentele de zi cu zi in fata, cu pictograme, si pe cele rare in submeniu", () => {
    const documents = find(menus().built, "Documente");
    expect(labels(documents)[0]).toBe("Factură nouă");
    expect(documents.items.filter((item) => item.title && !item.items).every((item) => item.icon)).toBe(true);
    const rare = documents.items.find((item) => item.title === "Alte operațiuni cu bani");
    expect(rare.items.map((item) => item.title)).toContain("Ordin nouă");
  });

  it("porneste returul dintr-un document ales", () => {
    const { built, actions } = menus();
    find(built, "Documente").items.find((item) => item.title === "Retur de la client…").run();
    expect(actions.pickSource).toHaveBeenCalledWith("client_return");
  });

  it("deschide un document nou din sablon, cu partenerul si randurile lui", () => {
    const template = { id: 1, name: "Abonament", doc_type: "invoice", partner: 7, lines: [{ product: 3, qty: "1", price: "10" }] };
    const { built, openDocument } = menus({ templates: [template, { id: 2, name: "Strain", doc_type: "necunoscut" }] });
    const from = find(built, "Documente").items.find((item) => item.title === "Din șablon");
    expect(from.items.map((item) => item.title)).toEqual(["Abonament", "Gestionează șabloanele…"]);
    from.items[0].run();
    expect(openDocument).toHaveBeenCalledWith("invoice", undefined, { partner: 7, contract: "", warehouse: "", note: "", lines: template.lines });
  });

  it("aduna Service in trei ferestre si arata ce asteapta la fiecare", () => {
    const { built, actions } = menus({ waiting: { bank: 3, incoming: 2, efactura: 1, onec_refused: 0, onec_pending: 5 } });
    const service = find(built, "Service");
    expect(labels(service)).toEqual(["Stare și sarcini", "Bancă", "e-Factura", "Sincronizare 1C"]);
    expect(service.items.filter((item) => item.title).map((item) => item.note)).toEqual([undefined, "3 rânduri de rezolvat", "3 de rezolvat", "5 așteaptă"]);
    service.items.find((item) => item.title === "Bancă").run();
    expect(actions.bankHub).toHaveBeenCalled();
  });

  it("pune in Ferestre comenzile de lucru si lista cu Alt+1…9", () => {
    const desk = { active: "b", closed: "Stare depozit", next: vi.fn(), previous: vi.fn(), closeActive: vi.fn(), reopen: vi.fn(), toggleSplit: vi.fn(), closeOthers: vi.fn() };
    const windows = [{ key: "a", title: "Produse", view: { kind: "directory" } }, { key: "b", title: "Factură FAC-1", view: { kind: "document", docType: "invoice" } }];
    const menu = find(menus({ windows, desk }).built, "Ferestre");
    expect(labels(menu)).toEqual([
      "Fereastra următoare", "Fereastra anterioară", "Închide fereastra", "Redeschide ultima închisă", "Două ferestre alături",
      "Închide celelalte", "Închide toate", "Produse", "Factură FAC-1",
    ]);
    const rows = menu.items.filter((item) => item.title === "Produse" || item.title === "Factură FAC-1");
    expect(rows.map((item) => [item.keys, Boolean(item.current), item.icon])).toEqual([["Alt+1", false, "package"], ["Alt+2", true, "receipt"]]);
    menu.items.find((item) => item.title === "Redeschide ultima închisă").run();
    expect(desk.reopen).toHaveBeenCalled();
  });

  it("deschide si sterge spatiile de lucru salvate", () => {
    const desk = { workspaces: [{ id: 1, name: "Dimineața" }], saveWorkspace: vi.fn(), openWorkspace: vi.fn(), removeWorkspace: vi.fn() };
    const spaces = find(menus({ desk }).built, "Ferestre").items.find((item) => item.title === "Spații de lucru");
    expect(spaces.items.map((item) => item.title)).toEqual(["Dimineața", "Șterge „Dimineața”"]);
    spaces.items[0].run();
    expect(desk.openWorkspace).toHaveBeenCalledWith({ id: 1, name: "Dimineața" });
  });
});
