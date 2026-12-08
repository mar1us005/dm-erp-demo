import { windowIcon } from "../lib/windows.js";
import { today } from "../lib/format.js";
import { keyLabel } from "../lib/keys.js";
import { shownDay } from "../lib/workDate.js";
/* Ierarhia meniului, ca in TN: Fisier, Nomenclatoare, Documente, Jurnale, Rapoarte, Service, Ferestre.
   Fisier e scurt: pagina de start, cautarea si documentele recente; data de lucru, Firma mea (date, depozite,
   numerotare), importul/exportul si Administrarea. Ce e personal (contul, securitatea, dispozitivele, afisarea,
   blocarea si iesirea) sta la clic pe nume; versiunea si noutatile, in meniul Ajutor.
   Administrare (o singura fereastra cu setari, conturi, jurnale si
   server, doar pentru administrator); Nomenclatoare = toate listele de baza; Service = lucrul zilnic cu banca, 1C si e-Factura.
   Documente si Jurnale sunt grupate pe aceleasi domenii, in aceeasi ordine.
   Fiecare comanda are un singur loc. Meniul arata doar ce permite rolul; regula reala se aplica pe server. */
const DOMAINS = [
  { title: "Cumpărători", journals: [["offer", "Oferte"], ["proforma", "Conturi de plată"], ["reservation", "Rezervări"], ["invoice", "Facturi"], ["client_return", "Retururi de la clienți"]] },
  { title: "Furnizori", journals: [["receipt", "Intrări marfă"], ["vendor_return", "Retururi la furnizori"], ["receipt_cost", "Cheltuieli pe intrări"]] },
  { title: "Depozit", journals: [["transfer", "Transferuri"], ["inventory", "Inventarieri"], ["revaluation", "Reevaluări de cost"], ["assembly", "Asamblări"], ["disassembly", "Dezasamblări"]] },
  { title: "Casă și bancă", journals: [["cash_in", "Încasări"], ["cash_out", "Plăți"], ["money_move", "Mutări de bani"], ["payment_order", "Ordine de plată"]] },
];

export const DOCUMENT_KEYS = { invoice: "Alt+N", receipt: "Alt+O", reservation: "Ctrl+R", transfer: "Alt+T", inventory: "Alt+I" };

export const canCreate = (access, code) => access.documents.includes(code);
const canRead = (access, code) => access.sees_all || canCreate(access, code);
export const canSee = (access, area) => access.sees_all || access.areas.includes(area);
export const isAdmin = (access) => Boolean(access?.areas?.includes("admin"));

/* Domeniile, plus "Alte documente" pentru tipurile noi, ca sa nu se piarda niciunul. */
function domains(types) {
  const known = new Set(DOMAINS.flatMap((domain) => domain.journals.map(([code]) => code)));
  const others = types.filter((type) => !known.has(type.code)).map((type) => [type.code, type.title]);
  return [...DOMAINS, { title: "Alte documente", journals: others }];
}

function present(journals, types, access) {
  return journals
    .map(([code, label]) => ({ type: types.find((item) => item.code === code), label }))
    .filter((entry) => entry.type && canRead(access, entry.type.code));
}

function section(title, items) {
  return items.length ? [{ heading: title }, ...items] : [];
}

/* Documentele noi, cu cele de zi cu zi in fata; cele rare stau intr-un submeniu. Retururile pornesc dintr-un document ales. */
const NEW_DOCUMENTS = [
  { title: "Cumpărători", types: ["invoice", "proforma", "offer", "reservation"], back: ["client_return", "Retur de la client…"] },
  { title: "Furnizori", types: ["receipt"], back: ["vendor_return", "Retur la furnizor…"] },
  { title: "Depozit", types: ["transfer", "inventory", "revaluation"], rare: { title: "Asamblare și dezasamblare", icon: "wrench", types: ["assembly", "disassembly"] } },
  { title: "Casă și bancă", types: ["cash_in", "cash_out"], rare: { title: "Alte operațiuni cu bani", icon: "wallet", types: ["money_move", "payment_order", "opening"] } },
];
const DOCUMENT_ICONS = {
  invoice: "receipt", proforma: "bill", offer: "offer", reservation: "bookmark", receipt: "inbox", transfer: "transfer", inventory: "clipboard", revaluation: "coins",
  assembly: "wrench", disassembly: "wrench", cash_in: "cashIn", cash_out: "cashOut", money_move: "transfer", payment_order: "bill", opening: "wallet",
};

/** Presetul unui document nou pornit dintr-un sablon: partenerul, depozitul si randurile lui. */
export const templatePreset = (template) => ({
  partner: template.partner ?? "", contract: template.contract ?? "", warehouse: template.warehouse ?? "", note: template.note ?? "", lines: template.lines ?? [],
});

function documentsMenu(types, { access, openDocument, actions, templates = [], scanCount = 0 }) {
  const fresh = (codes) => codes
    .map((code) => types.find((type) => type.code === code))
    .filter((type) => type && !type.needs_source && canCreate(access, type.code))
    .map((type) => ({ title: type.new_title, icon: DOCUMENT_ICONS[type.code], keys: DOCUMENT_KEYS[type.code], run: () => openDocument(type.code) }));
  const known = new Set(NEW_DOCUMENTS.flatMap((group) => [...group.types, ...(group.rare?.types ?? []), group.back?.[0]]));
  const groups = NEW_DOCUMENTS.flatMap((group) => {
    const rare = group.rare ? fresh(group.rare.types) : [];
    const back = group.back && types.some((type) => type.code === group.back[0]) && canCreate(access, group.back[0])
      ? [{ title: group.back[1], icon: "undo", run: () => actions.pickSource(group.back[0]) }] : [];
    return section(group.title, [
      ...fresh(group.types), ...back,
      ...(rare.length > 1 ? [{ title: group.rare.title, icon: group.rare.icon, pinnable: false, items: rare }] : rare),
    ]);
  });
  const others = section("Alte documente", fresh(types.filter((type) => !known.has(type.code)).map((type) => type.code)));
  const mine = templates.filter((template) => canCreate(access, template.doc_type));
  const extra = [
    ...(mine.length ? [{
      title: "Din șablon", icon: "copy", pinnable: false,
      items: [
        ...mine.map((template) => ({ title: template.name, run: () => openDocument(template.doc_type, undefined, templatePreset(template)) })),
        { title: "Gestionează șabloanele…", run: actions.templates },
      ],
    }] : []),
    ...(access.scans ? [{ title: "Depozit: scanare", icon: "scan", note: scanCount ? `${scanCount} de scanat` : undefined, run: () => actions.scanQueue() }] : []),
  ];
  const items = [...groups, ...others, ...(extra.length && (groups.length || others.length) ? [{ separator: true }] : []), ...extra];
  return items.length ? { title: "Documente", items } : null;
}

const DOMAIN_ICONS = { "Cumpărători": "receipt", Furnizori: "inbox", Depozit: "clipboard", "Casă și bancă": "wallet", "Alte documente": "bill" };

/* Sus jurnalele mari; dedesubt, jurnalele pe tip de document, stranse in submeniuri pe domenii. */
function journalsMenu(types, { access, actions }) {
  const groups = domains(types)
    .map((domain) => ({
      title: domain.title, icon: DOMAIN_ICONS[domain.title], pinnable: false,
      items: present(domain.journals, types, access).map(({ type, label }) => ({ title: label, run: () => actions.journal(type.code, `Jurnal: ${label}`) })),
    }))
    .filter((group) => group.items.length);
  return {
    title: "Jurnale",
    items: [
      { title: "Jurnal general", icon: "book", keys: keyLabel("journal"), run: () => actions.journal() },
      { title: "Jurnal pe parteneri", icon: "users", keys: keyLabel("clientJournal"), run: () => actions.clientJournal() },
      // Banca (cu jurnalul ei) se deschide din Service si din bara rapida; aici nu se repeta.
      ...(groups.length ? [{ separator: true }, ...groups] : []),
    ],
  };
}

/* Rapoartele pe domenii: marfa, vanzari, bani, parteneri si verificarile cu 1C. Fiecare rol vede doar ce are voie. */
function reportsMenu(actions, access) {
  const products = canSee(access, "products");
  const money = canSee(access, "treasury");
  const partners = canSee(access, "partners");
  return [
    ...section("Marfă", [
      { title: "Stare depozit", icon: "package", keys: keyLabel("stock"), run: actions.stock },
      products && { title: "Mișcarea stocului", icon: "transfer", run: actions.stockMovement },
      products && { title: "De comandat", icon: "inbox", run: actions.reorder },
      products && { title: "Vechimea stocului", icon: "history", run: actions.aging },
      products && { title: "Marfă fără mișcare", icon: "clipboard", run: actions.deadStock },
      { title: "Registrul seriilor", icon: "barcode", keys: keyLabel("serials"), run: actions.serials },
    ].filter(Boolean)),
    ...section("Vânzări", [
      money && { title: "Vânzări și rentabilitate", icon: "coins", run: actions.profit },
      { title: "Vânzători și bonusuri", icon: "users", run: actions.bonus },
    ].filter(Boolean)),
    ...section("Bani", money ? [
      { title: "Profit și pierdere pe lună", icon: "book", run: actions.pnl },
      { title: "Registrul de casă", icon: "cash", run: actions.cashRegister },
      { title: "Fișa contului de bani", icon: "bank", run: actions.accountCard },
      { title: "Diferențe de curs", icon: "coins", run: actions.fxDifferences },
    ] : []),
    ...section("Parteneri", [
      partners && { title: "De încasat", icon: "cashIn", run: actions.receivables },
      money && { title: "De plătit", icon: "cashOut", run: actions.payables },
      partners && { title: "Fișă partener", icon: "contract", run: actions.partnerCard },
    ].filter(Boolean)),
    ...section("Verificări", money ? [
      { title: "Verificare cu agenții (valută)", icon: "undo", run: actions.agentReconcile },
      { title: "Solduri parteneri DM ↔ 1C", icon: "list", run: actions.partners1c },
    ] : []),
  ];
}

const count = (value, one, many) => (value ? `${value} ${value === 1 ? one : many}` : undefined);

/* Service: starea legaturilor, apoi banca, e-Factura si 1C, fiecare intr-o fereastra. Langa fiecare, ce asteapta de la om. */
function serviceMenu(actions, access, waiting = {}) {
  const bank = access.areas.includes("treasury");
  const invoices = canSee(access, "incoming") || canSee(access, "efactura");
  const onec = canSee(access, "sync1c");
  const work = [
    bank && { title: "Bancă", icon: "bank", note: count(waiting.bank, "rând de rezolvat", "rânduri de rezolvat"), run: actions.bankHub },
    invoices && { title: "e-Factura", icon: "receipt", note: count((waiting.incoming ?? 0) + (waiting.efactura ?? 0), "de rezolvat", "de rezolvat"), run: actions.efacturaHub },
    onec && { title: "Sincronizare 1C", icon: "transfer", note: count(waiting.onec_refused, "refuzat", "refuzate") ?? count(waiting.onec_pending, "așteaptă", "așteaptă"), run: actions.sync1c },
  ].filter(Boolean);
  if (!work.length) return null;
  return { title: "Service", items: [
    { title: "Stare și sarcini", icon: "settings", run: actions.serviceStatus },
    { separator: true },
    ...work,
  ] };
}

/* Ferestre: trecerea de la una la alta, inchiderea si redeschiderea, doua ferestre alaturi, spatiile de lucru salvate
   si lista ferestrelor deschise (primele noua au Alt+1…9). */
function windowsMenu(windows, closeAll, activate, desk = {}) {
  const sets = desk.workspaces ?? [];
  if (!windows.length && !desk.closed && !sets.length) return { title: "Ferestre", items: [{ heading: "Nicio fereastră deschisă" }] };
  const some = windows.length > 0;
  const spaces = desk.saveWorkspace ? [{
    title: "Spații de lucru", icon: "layers", pinnable: false,
    items: [
      ...sets.map((set) => ({ title: set.name, run: () => desk.openWorkspace(set) })),
      ...(some ? [{ title: "Salvează ferestrele de acum…", run: desk.saveWorkspace }] : []),
      ...sets.map((set) => ({ title: `Șterge „${set.name}”`, run: () => desk.removeWorkspace(set) })),
    ],
  }].filter((item) => item.items.length) : [];
  const commands = [
    ...(windows.length > 1 ? [
      { title: "Fereastra următoare", icon: "next", keys: keyLabel("nextWindow"), pinnable: false, run: desk.next },
      { title: "Fereastra anterioară", icon: "previous", keys: keyLabel("prevWindow"), pinnable: false, run: desk.previous },
    ] : []),
    ...(desk.active ? [{ title: "Închide fereastra", icon: "close", keys: keyLabel("closeWindow"), pinnable: false, run: desk.closeActive }] : []),
    ...(desk.closed ? [{ title: "Redeschide ultima închisă", icon: "reopen", keys: keyLabel("reopenWindow"), note: desk.closed, pinnable: false, run: desk.reopen }] : []),
    ...(windows.length > 1 && desk.toggleSplit ? [{ title: desk.split ? "Nu mai arăta alături" : "Două ferestre alături", icon: "columns", pinnable: false, run: desk.toggleSplit }] : []),
    ...(windows.length > 1 && desk.closeOthers && desk.active ? [{ title: "Închide celelalte", pinnable: false, run: desk.closeOthers }] : []),
    ...(some ? [{ title: "Închide toate", pinnable: false, run: closeAll }] : []),
    ...spaces,
  ].filter((item) => item.run || item.items);
  return {
    title: "Ferestre",
    items: [
      ...commands,
      ...(some && commands.length ? [{ separator: true }] : []),
      ...windows.map((item, index) => ({
        title: item.title, icon: windowIcon(item.view), keys: index < 9 ? `Alt+${index + 1}` : undefined, current: item.key === desk.active,
        pinnable: false, run: () => activate(item.key),
      })),
    ],
  };
}

export function buildMenus({ types, windows, actions, openDocument, closeAll, activate, access, recent = [], workDay = today(), templates = [], scanCount = 0, waiting = {}, desk = {} }) {
  const context = { actions, openDocument, access, templates, scanCount };
  return [
    { title: "Fișier", items: [
      { title: "Pagina de start", icon: "home", keys: keyLabel("home"), pinnable: false, run: actions.home },
      { title: "Caută", icon: "search", keys: keyLabel("search"), pinnable: false, run: actions.search },
      ...(recent.length ? [{
        title: "Documente recente", icon: "history", pinnable: false,
        items: recent.map((doc) => ({ title: doc.title, run: () => openDocument(doc.docType, doc.docId) })),
      }] : []),
      { separator: true },
      ...(isAdmin(access) ? [{ title: "Data de lucru", icon: "calendar", note: shownDay(workDay), pinnable: false, run: actions.workDate }] : []),
      { title: "Firma mea", icon: "building", run: () => actions.company() },
      { title: "Import și export", icon: "transfer", run: actions.exportData },
      ...(isAdmin(access) ? [{ title: "Administrare", icon: "settings", run: () => actions.admin() }] : []),
    ] },
    { title: "Nomenclatoare", items: [
      { title: "Produse", icon: "package", keys: keyLabel("products"), run: actions.products },
      { title: "Prețuri și grile", icon: "tags", run: actions.prices },
      ...(canSee(access, "products") ? [{ title: "Coduri de furnizor", icon: "barcode", run: actions.supplierCodes }] : []),
      { separator: true },
      { title: "Agenți", icon: "users", keys: keyLabel("partners"), run: actions.partners },
      { title: "Contracte", icon: "contract", run: actions.contracts },
      { separator: true },
      // Acelasi nume pentru toti; cine nu lucreaza cu banii deschide doar cursurile valutare.
      { title: "Bani", icon: "wallet", run: canSee(access, "treasury") ? () => actions.money() : actions.rates },
      { title: "Liste din 1C", icon: "list", run: () => actions.lists("units") },
    ] },
    documentsMenu(types, context),
    journalsMenu(types, context),
    { title: "Rapoarte", items: reportsMenu(actions, access) },
    serviceMenu(actions, access, waiting),
    windowsMenu(windows, closeAll, activate, desk),
    // Ajutor: versiunea instalata si ce s-a schimbat (fereastra „Despre DM”, pe fila ei) si instalatorul pentru alt calculator.
    { title: "Ajutor", items: [
      { title: "Versiune", icon: "info", pinnable: false, run: () => actions.about() },
      { title: "Ce e nou", icon: "history", pinnable: false, run: () => actions.news() },
      { separator: true },
      { title: "Instalează DM pe un calculator", icon: "install", pinnable: false, run: () => actions.clientSetup() },
    ] },
  ].filter(Boolean);
}
