import { printDocument } from "../lib/printDirect.js";
import { Dialog } from "../components/Dialog.jsx";
import { listPref, setListPref, useRemembered } from "../lib/listPrefs.js";
import { copyText } from "../lib/tableMenu.js";
import { closedPush, moveTab, saveable, stepKey, toRight } from "../lib/windows.js";
import { TabBar } from "./TabBar.jsx";
import { canClose } from "../lib/closeGuards.js";
import { SourceDialog, TemplatesDialog } from "../features/documents/DocStart.jsx";
import { loadListPrefs } from "../lib/listPrefs.js";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { TwoFactor } from "../features/admin/TwoFactor.jsx";
import { ConfirmHost, confirmAction } from "../components/Confirm.jsx";
import { TableMenuHost } from "../components/TableMenu.jsx";
import { DisplaySettings } from "../features/admin/DisplaySettings.jsx";
import { actionFor, comboOf, keyLabel } from "../lib/keys.js";
import { apply as applyDisplay, clean as cleanDisplay, keepWindows, keptWindows, remember, remembered } from "../lib/display.js";
import { Home } from "../features/home/Home.jsx";
import { QuickSearch } from "../features/home/QuickSearch.jsx";
import { menuCommands } from "../features/home/homeData.js";
import { setPrintCompany } from "../lib/printSheet.js";
import { RECONNECTED } from "../components/ConnectionBanner.jsx";
import { ErrorBoundary } from "../components/ErrorBoundary.jsx";
import { useList } from "../hooks/useList.js";
import { downloadFile, request } from "../lib/api.js";
import { recentDocuments, rememberDocument } from "../lib/recent.js";
import { emptyDesk, hideNotice, pinnedCommands, pinnedWindows, storeDesk, toggleCommand, toggleWindow, visibleNotices } from "../lib/pins.js";
import { today } from "../lib/format.js";
import { ContextMenu } from "../components/ContextMenu.jsx";
import { signal } from "../features/counting/countTools.js";
import { setWorkDate, workDate } from "../lib/workDate.js";
import { AboutDialog, LockScreen, WorkDateDialog } from "../features/desk/Desk.jsx";
import { Refs } from "../state/refs.js";
import { MenuBar } from "./MenuBar.jsx";
import { buildMenus, canSee, isAdmin, templatePreset } from "./menus.js";

const WINDOW_KEYS = { products: "Alt+H", partners: "Alt+K", "journal-all": "Alt+J", "journal-clients": "Alt+L", stock: "Alt+S", serials: "Alt+F" };
import { QuickBar } from "./QuickBar.jsx";
import { StatusBar } from "./StatusBar.jsx";
import { WindowView, knownKind } from "./WindowView.jsx";

export function Workspace({ onLogout }) {
  const meList = useList("/api/me/");
  const me = meList.rows;
  const reloadMe = meList.reload;
  const [version, setVersion] = useState(0);
  const bump = useCallback(() => setVersion((v) => v + 1), []);
  // Dupa o cadere a legaturii, utilizatorul si listele se reincarca singure; ferestrele deschise urmeaza versiunea.
  useEffect(() => {
    const again = () => { reloadMe(); bump(); };
    window.addEventListener(RECONNECTED, again);
    return () => window.removeEventListener(RECONNECTED, again);
  }, [reloadMe, bump]);
  const companies = useList("/api/companies/", version).rows;
  useEffect(() => { setPrintCompany(companies[0]?.name); }, [companies]);
  const partners = useList("/api/partners/", version).rows;
  const products = useList("/api/products/", version).rows;
  const warehouses = useList("/api/warehouses/", version).rows;
  const moneyAccounts = useList("/api/money-accounts/", version).rows;
  const categories = useList("/api/categories/", version).rows;
  const types = useList("/api/document-types/").rows;
  const [windows, setWindows] = useState([]);
  const [active, setActive] = useState(null);
  const [searching, setSearching] = useState(false);
  const counter = useRef(0);
  const [display, setDisplay] = useState(remembered);
  const [showDisplay, setShowDisplay] = useState(false);
  const started = useRef(false);
  const [showAbout, setShowAbout] = useState(false);
  const [locked, setLocked] = useState(false);
  const [workDay, setWorkDay] = useState(workDate());
  const [askWorkDay, setAskWorkDay] = useState(false);
  const [notices, setNotices] = useState([]);
  const [waiting, setWaiting] = useState({});
  const [pickSource, setPickSource] = useState(null);
  const [showTemplates, setShowTemplates] = useState(false);
  const [recent, setRecent] = useState([]);
  const [pinned, setPinned] = useState([]);
  const [startup, setStartup] = useState([]);
  const [hidden, setHidden] = useState(0);
  const [tabMenu, setTabMenu] = useState(null);
  const [closed, setClosed] = useState([]);
  const [split, setSplit] = useState(null);
  const [naming, setNaming] = useState(null);
  const [crowded, setCrowded] = useState(false);
  const [workspaces, setWorkspaces] = useRemembered("workspaces", "sets", []);
  const [menuAsk, setMenuAsk] = useState(0);
  const deskReady = useRef(false);
  const userRef = useRef("");
  userRef.current = me.username || "";
  const lock = useCallback(() => {
    request("/api/me/lock/", { method: "POST" }).then(() => setLocked(true)).catch(() => { /* fara legatura ecranul ramane deschis */ });
  }, []);
  useEffect(() => {
    if (!me.username) return;
    setLocked(Boolean(me.locked));
    setRecent(recentDocuments(me.username));
    setPinned(pinnedCommands(me.username));
    setStartup(pinnedWindows(me.username));
  }, [me.username, me.locked]);
  // Ecranul se blocheaza singur dupa minutele fara activitate alese de administrator (0 = niciodata).
  useEffect(() => {
    const minutes = Number(me.lock_idle_minutes || 0);
    if (!minutes || locked) return undefined;
    let last = Date.now();
    const touch = () => { last = Date.now(); };
    const events = ["mousemove", "mousedown", "keydown", "wheel", "touchstart"];
    events.forEach((name) => window.addEventListener(name, touch, { passive: true }));
    const timer = setInterval(() => { if (Date.now() - last >= minutes * 60000) lock(); }, 15000);
    return () => { clearInterval(timer); events.forEach((name) => window.removeEventListener(name, touch)); };
  }, [me.lock_idle_minutes, locked, lock]);
  // Ce il asteapta pe utilizator: documente venite de la depozit, sincronizari esuate, facturi respinse.
  useEffect(() => {
    if (!me.role || locked) return undefined;
    const load = () => {
      request("/api/notifications/").then(setNotices).catch(() => setNotices([]));
      // Numerele din meniul Service: ce asteapta la banca, 1C si e-Factura.
      request("/api/service/waiting/").then(setWaiting).catch(() => setWaiting({}));
    };
    load();
    const timer = setInterval(load, Number(display.bellevery || 1) * 60000);
    return () => clearInterval(timer);
  }, [me.role, locked, version, display.bellevery]);
  // O notificare noua se aude, daca omul a ales asa.
  const heard = useRef(0);
  useEffect(() => {
    if (display.bellsound === "on" && notices.length > heard.current) signal(true);
    heard.current = notices.length;
  }, [notices, display.bellsound]);

  const open = useCallback((key, title, view) => {
    // O fereastra deja deschisa primeste vederea noua: asa ii poti cere ceva (de exemplu un partener nou).
    setWindows((list) => (list.some((w) => w.key === key) ? list.map((w) => (w.key === key ? { ...w, view } : w)) : [...list, { key, title, view }]));
    setActive(key);
  }, []);
  const close = useCallback((key) => {
    setWindows((list) => {
      const gone = list.find((w) => w.key === key);
      if (gone) setClosed((rows) => closedPush(rows, gone));
      const rest = list.filter((w) => w.key !== key);
      setActive((current) => (current === key ? rest.at(-1)?.key ?? null : current));
      return rest;
    });
  }, []);
  const retitle = useCallback((key, title) => {
    if (key.startsWith("doc-")) {
      // Documentul isi afla numarul dupa incarcare: lista de recente il tine cu numele adevarat.
      setRecent((rows) => {
        const row = rows.find((item) => `doc-${item.docId}` === key);
        return row && row.title !== title ? rememberDocument(userRef.current, { ...row, title }) : rows;
      });
    }
    setWindows((list) => (list.some((w) => w.key === key && w.title !== title)
      ? list.map((w) => (w.key === key ? { ...w, title } : w))
      : list));
  }, []);
  const openDocument = useCallback((docType, docId, preset) => {
    const key = docId ? `doc-${docId}` : `new-${(counter.current += 1)}`;
    const type = types.find((t) => t.code === docType);
    open(key, (docId ? type?.title : type?.new_title) ?? "Document", { kind: "document", docType, docId, preset });
    if (docId) setRecent(rememberDocument(userRef.current, { docId, docType, title: type?.title ?? "Document" }));
  }, [open, types]);
  // Tipareste direct (fereastra de tipar a browserului); previzualizarea in fila ei ramane in „Mai multe”.
  const openPrint = useCallback((docId, title, form = "") => printDocument(docId, me, form), [me]);
  const openPreview = useCallback((docId, title, form = "") => {
    open(`print-${docId}${form ? `-${form}` : ""}`, title, { kind: "print", docId, form });
  }, [open]);
  const openSource = useCallback((id) => {
    request(`/api/documents/${id}/`).then((doc) => openDocument(doc.doc_type, doc.id));
  }, [openDocument]);

  const actions = useMemo(() => ({
    products: () => open("products", "Produse", { kind: "directory", directory: "products" }),
    partners: () => open("partners", "Agenți", { kind: "directory", directory: "partners" }),
    newPartner: () => open("partners", "Agenți", { kind: "directory", directory: "partners", startNew: Date.now() }),
    receivables: () => open("receivables", "De încasat", { kind: "receivables" }),
    rates: () => open("money", "Bani", { kind: "money", tab: "rates", asked: Date.now() }),
    journal: (code, title) => open(`journal-${code ?? "all"}`, title ?? "Jurnal general", { kind: "journal", docType: code }),
    clientJournal: () => open("journal-clients", "Jurnal pe parteneri", { kind: "journal", mode: "clients" }),
    partnerJournal: (partner) => open(`journal-partner-${partner.id}`, `Jurnal: ${partner.name}`, { kind: "journal", mode: "clients", partnerId: partner.id }),
    stock: () => open("stock", "Stare depozit", { kind: "stock" }),
    serials: () => open("serials", "Registrul seriilor", { kind: "serials" }),
    aging: () => open("aging", "Vechimea stocului", { kind: "aging" }),
    profit: () => open("profit", "Vânzări și rentabilitate", { kind: "profit" }),
    sales: () => open("profit", "Vânzări și rentabilitate", { kind: "profit", group: "product", asked: Date.now() }),
    stockMovement: () => open("stock-movement", "Mișcarea stocului", { kind: "stockMovement" }),
    deadStock: () => open("dead-stock", "Marfă fără mișcare", { kind: "deadStock" }),
    payables: () => open("payables", "De plătit", { kind: "payables" }),
    fxDifferences: () => open("fx-differences", "Diferențe de curs", { kind: "fxDifferences" }),
    cashRegister: () => open("cash-register", "Registrul de casă", { kind: "cashRegister" }),
    // „De la cifra la documente”: jurnalul, cu filtrele cifrei pe care s-a dat clic.
    journalFor: ({ docType, title, ...start }) => open(`journal-${docType ?? "all"}`, title ?? "Jurnal general", { kind: "journal", docType, start: { ...start, asked: Date.now() } }),
    pnl: () => open("pnl", "Profit și pierdere pe lună", { kind: "pnl" }),
    bonus: () => open("bonus", "Vânzători și bonusuri", { kind: "bonus" }),
    bank: () => open("bank-hub", "Bancă", { kind: "bankHub", tab: "import", asked: Date.now() }),
    maib: () => open("bank-hub", "Bancă", { kind: "bankHub", tab: "accounts", asked: Date.now() }),
    bankHub: () => open("bank-hub", "Bancă", { kind: "bankHub" }),
    efacturaHub: () => open("efactura-hub", "e-Factura", { kind: "efacturaHub" }),
    serviceStatus: () => open("service-status", "Stare și sarcini", { kind: "serviceStatus" }),
    bankJournal: () => open("bank-hub", "Bancă", { kind: "bankHub", tab: "journal", asked: Date.now() }),
    partners1c: () => open("partners-1c", "Solduri parteneri DM ↔ 1C", { kind: "partners1c" }),
    money: (tab) => open("money", "Bani", { kind: "money", tab, asked: Date.now() }),
    categories: () => open("money", "Bani", { kind: "money", tab: "categories", asked: Date.now() }),
    contracts: () => open("contracts", "Contracte", { kind: "contracts" }),
    lists: (list) => open("lists", "Liste din 1C", { kind: "lists", list, asked: Date.now() }),
    bankRules: () => open("money", "Bani", { kind: "money", tab: "rules", asked: Date.now() }),
    supplierCodes: () => open("supplier-codes", "Coduri de furnizor", { kind: "supplierCodes" }),
    // Firma mea: o singura fereastra; `tab` alege sectiunea (company, warehouses, numbering).
    company: (tab) => open("company", "Firma mea", { kind: "company", tab, asked: Date.now() }),
    warehouses: () => open("company", "Firma mea", { kind: "company", tab: "warehouses", asked: Date.now() }),
    home: () => setActive(null),
    incoming: () => open("efactura-hub", "e-Factura", { kind: "efacturaHub", tab: "incoming", asked: Date.now() }),
    efacturaOutgoing: () => open("efactura-hub", "e-Factura", { kind: "efacturaHub", tab: "outgoing", asked: Date.now() }),
    efacturaPartners: () => open("efactura-hub", "e-Factura", { kind: "efacturaHub", tab: "partners", asked: Date.now() }),
    sync1c: () => open("sync1c", "Sincronizare 1C", { kind: "sync1c" }),
    // Administrare: o singura fereastra; `tab` alege sectiunea (maib, users, health...).
    admin: (tab, params) => open("admin", "Administrare", { kind: "admin", tab, params, asked: Date.now() }),
    // Pagina de start trimite aici de la semnalul despre copia de siguranta.
    backups: () => open("admin", "Administrare", { kind: "admin", tab: "server", asked: Date.now() }),
    account: (tab) => open("account", "Contul meu", { kind: "account", tab, asked: Date.now() }),
    display: () => setShowDisplay(true),
    logout: () => onLogout(),
    partnerCard: () => open("card-partners", "Fișă partener", { kind: "statement", subject: "partners" }),
    clientCard: (partner) => open(`client-${partner.id}`, `Fișa: ${partner.name}`, { kind: "client", partnerId: partner.id }),
    prices: () => open("prices", "Prețuri și grile", { kind: "prices" }),
    productCard: (product) => open(`product-${product.id}`, `Fișa: ${product.name}`, { kind: "productCard", productId: product.id }),
    reorder: () => open("reorder", "De comandat", { kind: "reorder" }),
    agentReconcile: () => open("agent-reconcile", "Verificare cu agenții", { kind: "agentReconcile" }),
    scanQueue: () => open("scan", "Depozit: scanare", { kind: "scan", tab: "queue", asked: Date.now() }),
    counts: () => open("scan", "Depozit: scanare", { kind: "scan", tab: "counts", asked: Date.now() }),
    pickSource: (code) => setPickSource(code),
    templates: () => setShowTemplates(true),
    accountCard: () => open("card-accounts", "Fișa contului de bani", { kind: "statement", subject: "accounts" }),
    search: () => setSearching(true),
    lock,
    about: () => setShowAbout(true),
    news: () => setShowAbout("news"),
    workDate: () => setAskWorkDay(true),
    // Ecranul de scaner: aceeasi aplicatie, doar cu numararea si documentele de scanat. Butonul „DM” de acolo aduce inapoi.
    scanner: () => { window.location.hash = "#scan"; },
    certificate: () => downloadFile("/api/certificate/", "DM-certificat.crt")
      .catch((e) => confirmAction({ title: "Certificatul nu poate fi descărcat", message: e.message, confirm: "Am înțeles", cancel: "Închide" })),
    clientSetup: () => downloadFile("/api/client/setup/", "DM-Setup.exe")
      .catch((e) => confirmAction({ title: "Instalatorul nu poate fi descărcat", message: e.message, confirm: "Am înțeles", cancel: "Închide" })),
    docSettings: () => open("company", "Firma mea", { kind: "company", tab: "numbering", asked: Date.now() }),
    exportData: () => open("exchange", "Import și export", { kind: "exchange", tab: "export", asked: Date.now() }),
    importData: () => open("exchange", "Import și export", { kind: "exchange", tab: "import", asked: Date.now() }),
  }), [open, onLogout, lock]);

  useEffect(() => {
    const create = (code) => me.documents?.includes(code) && openDocument(code);
    // Combinatiile vin din setarile utilizatorului (Fisier → Setari afisare → Taste).
    const run = {
      products: actions.products,
      partners: actions.partners,
      journal: () => actions.journal(),
      clientJournal: () => actions.clientJournal(),
      bankJournal: actions.bankJournal,
      stock: actions.stock,
      serials: actions.serials,
      invoice: () => create("invoice"),
      receipt: () => create("receipt"),
      transfer: () => create("transfer"),
      inventory: () => create("inventory"),
      reservation: () => create("reservation"),
      cashIn: () => create("cash_in"),
      cashOut: () => create("cash_out"),
      search: actions.search,
      home: () => setActive(null),
      display: actions.display,
      lock: actions.lock,
      menu: () => setMenuAsk((n) => n + 1),
      company: () => actions.company(),
      admin: () => isAdmin(me) && actions.admin(),
      exchange: actions.exportData,
      nextWindow: () => deskRef.current.next(),
      prevWindow: () => deskRef.current.previous(),
      closeWindow: () => deskRef.current.closeActive(),
      reopenWindow: () => deskRef.current.reopen(),
    };
    // Combinatiile obisnuite din alte programe merg si ele, acolo unde browserul le lasa sa ajunga la aplicatie.
    const fixedKeys = { "ctrl+tab": "nextWindow", "ctrl+shift+tab": "prevWindow", "ctrl+shift+t": "reopenWindow" };
    const handler = (event) => {
      const combo = comboOf(event);
      const digit = /^alt\+([1-9])$/.exec(combo);
      if (digit && !actionFor(combo) && !document.querySelector(".dialog")) {
        const target = deskRef.current.windows[Number(digit[1]) - 1];
        if (target) { event.preventDefault(); setActive(target.key); }
        return;
      }
      const action = actionFor(combo) ?? fixedKeys[combo];
      if (action && run[action]) {
        event.preventDefault();
        run[action]();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [actions, openDocument, me]);

  // Setarile de afisare ale utilizatorului vin de pe server; apoi se deschide ce a ales „La pornire”.
  useEffect(() => {
    if (!me.username) return;
    // Alegerile omului (bara rapida, ferestre la pornire, documente recente) stau pe cont si il urmeaza pe orice calculator.
    const desk = request("/api/me/desk/").then((saved) => {
      loadListPrefs(saved.lists);
      if (emptyDesk(saved)) {
        const local = { commands: pinnedCommands(me.username), windows: pinnedWindows(me.username), recent: recentDocuments(me.username) };
        if (!emptyDesk(local)) request("/api/me/desk/", { method: "PUT", body: local }).catch(() => { /* raman pe acest calculator */ });
      } else {
        storeDesk(me.username, saved);
        setPinned(saved.commands);
        setStartup(saved.windows);
        setRecent(saved.recent);
      }
      // Dupa o actualizare, noutatile se arata o singura data.
      request("/api/about/").then((info) => {
        if (info.version !== "dezvoltare" && info.version !== saved.seen_version) {
          setShowAbout("news");
          request("/api/me/desk/", { method: "PUT", body: { seen_version: info.version } }).catch(() => { /* se arata din nou data viitoare */ });
        }
      }).catch(() => { /* fara noutati */ });
    }).catch(() => { /* fara retea raman alegerile de pe acest calculator */ }).finally(() => { deskReady.current = true; });
    Promise.all([request("/api/me/display/"), desk]).then(([prefs]) => {
      const clean = cleanDisplay(prefs);
      applyDisplay(clean);
      remember(clean);
      setDisplay(clean);
      if (started.current) return;
      started.current = true;
      // Ferestrele fixate cu clic dreapta pe fila se deschid la fiecare pornire, inaintea celor alese „La pornire”.
      const fixed = pinnedWindows(me.username).filter((w) => knownKind(w.view.kind));
      if (fixed.length) setWindows(fixed);
      if (clean.start === "products") actions.products();
      else if (clean.start === "journal") actions.journal();
      else if (clean.start === "restore") {
        // O fereastra tinuta minte dintr-o versiune veche poate avea un ecran care nu mai exista.
        const kept = keptWindows(me.username).filter((w) => knownKind(w.view?.kind) && !fixed.some((f) => f.key === w.key));
        if (kept.length) {
          setWindows([...fixed, ...kept]);
          setActive(kept.at(-1).key);
        }
      }
    }).catch(() => { started.current = true; });
  }, [me.username]);
  useEffect(() => {
    if (me.username && started.current) keepWindows(me.username, windows);
  }, [me.username, windows]);
  // Orice schimbare a alegerilor urca pe cont, la scurt timp dupa ce s-a facut.
  useEffect(() => {
    if (!me.username || !deskReady.current) return undefined;
    const timer = setTimeout(() => {
      request("/api/me/desk/", { method: "PUT", body: { commands: pinned, windows: startup, recent } }).catch(() => { /* raman pe acest calculator */ });
    }, 800);
    return () => clearTimeout(timer);
  }, [me.username, pinned, startup, recent]);
  const toggleTheme = useCallback(() => {
    const next = { ...display, theme: display.theme === "dark" || (display.theme === "auto" && document.documentElement.dataset.theme === "dark") ? "light" : "dark" };
    applyDisplay(next);
    remember(next);
    setDisplay(next);
    request("/api/me/display/", { method: "PUT", body: next }).catch(() => { /* ramane pe acest calculator */ });
  }, [display]);

  const openTabMenu = (event, w) => {
    event.preventDefault();
    const fixed = startup.some((row) => row.key === w.key);
    setTabMenu({ x: event.clientX, y: event.clientY, items: [
      { label: "Închide", keys: keyLabel("closeWindow"), onSelect: () => askClose(w.key) },
      { label: "Închide celelalte", disabled: windows.length < 2, onSelect: () => closeMany(w.key) },
      { label: "Închide cele din dreapta", disabled: !toRight(windows, w.key).length, onSelect: () => closeSome(toRight(windows, w.key)) },
      { label: "Închide toate", onSelect: () => closeMany() },
      { label: "Redeschide ultima închisă", keys: keyLabel("reopenWindow"), disabled: !closed.length, onSelect: reopen },
      "-",
      { label: split === w.key ? "Nu mai arăta alături" : "Arată alături", disabled: windows.length < 2, onSelect: () => (split === w.key ? setSplit(null) : showBeside(w.key)) },
      { label: "Deschide la pornire", checked: fixed, disabled: w.key.startsWith("new-"), onSelect: () => setStartup(toggleWindow(me.username, w)) },
      "-",
      { label: "Copiază numele", onSelect: () => copyText(w.title) },
    ] });
  };
  const shownNotices = useMemo(() => visibleNotices(me.username || "", notices, today()), [me.username, notices, hidden]);
  // O fereastra cu modificari nesalvate intreaba inainte sa se inchida.
  const askClose = useCallback(async (key) => { if (await canClose(key)) close(key); }, [close]);
  const windowKeys = useRef([]);
  windowKeys.current = windows.map((w) => w.key);
  const closeMany = useCallback(async (keep) => {
    for (const key of windowKeys.current) if (key !== keep && !(await canClose(key))) return;
    setWindows((list) => list.filter((item) => item.key === keep));
    setActive(keep ?? null);
  }, []);
  const closeAll = useCallback(() => { closeMany(); }, [closeMany]);
  const closeSome = async (keys) => {
    for (const key of keys) if (!(await canClose(key))) return;
    keys.forEach((key) => close(key));
  };
  const reopen = () => {
    const last = closed.at(-1);
    if (!last) return;
    setClosed((rows) => rows.slice(0, -1));
    open(last.key, last.title, last.view);
  };
  // Doua ferestre alaturi: cea activa in stanga, cea aleasa in dreapta.
  const showBeside = (key) => {
    if (key === active) {
      const other = windows.findLast((w) => w.key !== key);
      if (!other) return;
      setSplit(key);
      setActive(other.key);
    } else {
      setSplit(key);
    }
  };
  const activate = useCallback((key) => {
    // Clic pe fila ferestrei din dreapta le schimba intre ele, ca sa nu ramana aceeasi fereastra de doua ori.
    setActive((current) => {
      setSplit((side) => (side === key ? current : side));
      return key;
    });
  }, []);
  useEffect(() => { if (split && !windows.some((w) => w.key === split)) setSplit(null); }, [split, windows]);
  // La multe ferestre aplicatia incetineste: o singura data, cand se trece de 20, propune inchiderea celor vechi.
  const many = windows.length > 14;
  useEffect(() => { setCrowded(many); }, [many]);
  // Spatiile de lucru: un set de ferestre sub un nume, tinut pe cont.
  const saveWorkspace = (event) => {
    event.preventDefault();
    const name = naming.trim().slice(0, 40);
    if (!name) return;
    const same = workspaces.find((set) => set.name === name);
    const id = same?.id ?? Math.max(0, ...workspaces.map((set) => set.id)) + 1;
    setListPref(`workspace-${id}`, "windows", saveable(windows).slice(-8));
    setWorkspaces([...workspaces.filter((set) => set.id !== id), { id, name }].slice(-12));
    setNaming(null);
  };
  const openWorkspace = (set) => {
    const rows = (listPref(`workspace-${set.id}`, "windows", []) ?? []).filter((w) => w?.key && knownKind(w.view?.kind));
    if (!rows.length) return;
    setWindows((list) => [...list, ...rows.filter((row) => !list.some((w) => w.key === row.key))]);
    setActive(rows.at(-1).key);
  };
  const desk = {
    windows, active, split, closed: closed.at(-1)?.title ?? "", workspaces,
    next: () => setActive(stepKey(windows, active, 1)),
    previous: () => setActive(stepKey(windows, active, -1)),
    closeActive: () => active && askClose(active),
    closeOthers: () => active && closeMany(active),
    reopen,
    toggleSplit: () => (split ? setSplit(null) : active ? showBeside(active) : windows[0] && showBeside(windows[0].key)),
    saveWorkspace: () => setNaming(""),
    openWorkspace,
    removeWorkspace: (set) => setWorkspaces(workspaces.filter((item) => item.id !== set.id)),
  };
  const deskRef = useRef(desk);
  deskRef.current = desk;
  const besides = Boolean(split && active && split !== active);
  const templates = useList(me.username ? "/api/document-templates/" : null, version).rows;
  const scanCount = Number.parseInt(notices.find((notice) => notice.kind === "warehouse")?.text ?? "", 10) || 0;
  const menus = useMemo(
    () => (me.role ? buildMenus({ types, windows, actions, openDocument, closeAll, activate, access: me, recent, workDay, templates, scanCount, waiting, desk: deskRef.current }) : []),
    [types, windows, actions, openDocument, closeAll, activate, me, display, recent, workDay, templates, scanCount, waiting, active, split, closed, workspaces],
  );
  // Comenzile puse in bara rapida cu clic dreapta pe meniu: se cauta dupa nume, ca sa ruleze mereu comanda de acum.
  const quick = useMemo(
    () => pinned.map((title) => menus.flatMap((entry) => entry.items).find((item) => item.title === title && item.run)).filter(Boolean),
    [pinned, menus],
  );

  const refs = useMemo(() => ({ actions, me, reloadMe, companies, partners, products, warehouses, moneyAccounts, categories, types, version, bump, openDocument, openSource, openPrint, openPreview }),
    [actions, me, reloadMe, companies, partners, products, warehouses, moneyAccounts, categories, types, version, bump, openDocument, openSource, openPrint, openPreview]);

  if (!me.username) return <main className="login"><p className="credit">Se încarcă…</p></main>;
  if (me.must_set_up_two_factor) {
    return (
      <main className="login">
        <div className="login-card wide">
          <h1>Pornește verificarea în doi pași</h1>
          <p className="muted">Administratorii intră doar cu parola și un cod din telefon. Configurează-l o singură dată, apoi continui.</p>
          <TwoFactor onEnabled={() => window.location.reload()} />
          <button className="link" onClick={onLogout}>Ieșire</button>
        </div>
      </main>
    );
  }
  if (!me.role) {
    return (
      <main className="login">
        <div className="login-card">
          <h1>Contul nu are un rol</h1>
          <p>Cere-i administratorului să îți atribuie un rol.</p>
          <button className="primary" onClick={onLogout}>Ieșire</button>
        </div>
      </main>
    );
  }

  return (
    <Refs.Provider value={refs}>
      <div className="desk">
        <MenuBar menus={menus} askOpen={menuAsk} hover={display.menuhover === "on"} onHome={() => setActive(null)} company={companies[0]?.name} user={me.name || me.username} role={me.role_title} device={me.device_name} onAccount={actions.account} onDisplay={actions.display} onLock={actions.lock} onLogout={onLogout} pinned={pinned} onPin={(title) => setPinned(toggleCommand(me.username, title))} onHideNotice={(notice) => { hideNotice(me.username, notice, today()); setHidden((n) => n + 1); }} notices={shownNotices} onNotice={(notice) => (notice.action === "document" ? openDocument(notice.doc_type, notice.doc) : actions[notice.action]?.())} dark={document.documentElement.dataset.theme === "dark"} onToggleTheme={toggleTheme} />
        <QuickBar home={!active} current={active} onHome={() => setActive(null)} actions={actions} openDocument={openDocument} access={me} extra={quick} onUnpin={(title) => setPinned(toggleCommand(me.username, title))} waiting={waiting} />
        <main className={besides ? "stage beside" : "stage"}>
          {!active && <ErrorBoundary where="Pagina de start" title="Pagina de start nu s-a putut afișa"><Home actions={actions} /></ErrorBoundary>}
          {searching && <QuickSearch commands={menuCommands(menus)} onClose={() => setSearching(false)} />}
          {windows.map((w) => (
            <section key={w.key} className={besides && w.key === split ? "window side" : "window"} hidden={w.key !== active && !(besides && w.key === split)} aria-label={w.title}>
              <header className="window-bar">
                <span className="window-dot" aria-hidden="true" />
                <h2>{w.title}</h2>
                {WINDOW_KEYS[w.key] && <kbd>{WINDOW_KEYS[w.key]}</kbd>}
                <span className="grow" />
                {besides && w.key === split && <button className="wide" title="Fereastra rămâne deschisă, dar nu mai stă alături" onClick={() => setSplit(null)}>Nu mai arăta alături</button>}
                <button aria-label={`Închide ${w.title}`} title={`Închide fereastra${keyLabel("closeWindow") ? ` (${keyLabel("closeWindow")})` : ""}`} onClick={() => askClose(w.key)}>×</button>
              </header>
              <div className="window-body">
                <ErrorBoundary where={w.title} onReset={() => close(w.key)}>
                  <WindowView view={w.view} ready={types.length > 0} guardKey={w.key} onClose={(sure) => (sure === true ? close(w.key) : askClose(w.key))} onTitle={(title) => retitle(w.key, title)} />
                </ErrorBoundary>
              </div>
            </section>
          ))}
        </main>
        {crowded && (
          <p className="notice crowded" role="status">
            Ai {windows.length} ferestre deschise și aplicația poate merge mai greu.
            <button type="button" className="link" onClick={() => closeSome(windows.slice(0, -8).map((w) => w.key))}>Închide-le pe cele mai vechi, păstrează ultimele 8</button>
            <button type="button" className="link" onClick={() => setCrowded(false)}>Le țin deschise</button>
          </p>
        )}
        <TabBar
          windows={windows} active={active} side={besides ? split : null} fixed={startup.map((row) => row.key)}
          onActivate={activate} onClose={askClose} onMenu={openTabMenu} onMove={(from, to) => setWindows((list) => moveTab(list, from, to))}
        />
        <StatusBar
          user={(me.username || "").toUpperCase()}
          company={companies[0]?.id}
          showSync={canSee(me, "sync1c")}
          admin={isAdmin(me)}
          onAlerts={() => actions.admin("health")}
          workDay={workDay}
          onPickDay={(day) => setWorkDay(setWorkDate(day))}
          lockedUntil={companies[0]?.locked_until}
          onSync={actions.sync1c}
          hint={[["products", "produse"], ["partners", "parteneri"], ["journal", "jurnal"], ["invoice", "factură"], ["receipt", "intrare"], ["stock", "stoc"]]
            .filter(([id]) => keyLabel(id)).map(([id, word]) => `${keyLabel(id)} ${word}`).join(" · ")}
        />
      </div>
      {showDisplay && <DisplaySettings current={display} onClose={() => setShowDisplay(false)} onSaved={setDisplay} pinned={pinned} onPinned={setPinned} startup={startup} onStartup={setStartup} />}
      <ConfirmHost />
      <TableMenuHost />
      {tabMenu && <ContextMenu {...tabMenu} onClose={() => setTabMenu(null)} />}
      {naming !== null && (
        <Dialog
          title="Spațiu de lucru nou" subtitle={`${saveable(windows).slice(-8).length} ferestre vor fi ținute minte`} size="small" onClose={() => setNaming(null)}
          footer={<><button type="button" onClick={() => setNaming(null)}>Anulează</button><button className="primary" form="workspace-form" disabled={!naming.trim()}>Salvează</button></>}
        >
          <form id="workspace-form" className="stack" onSubmit={saveWorkspace}>
            <label>Nume<input data-autofocus maxLength={40} placeholder="Dimineața" value={naming} onChange={(e) => setNaming(e.target.value)} /></label>
          </form>
        </Dialog>
      )}
      {pickSource && (
        <SourceDialog docType={pickSource} title={pickSource === "vendor_return" ? "Retur la furnizor" : "Retur de la client"} onClose={() => setPickSource(null)} />
      )}
      {showTemplates && (
        <TemplatesDialog templates={templates} onClose={() => setShowTemplates(false)} onOpen={(row) => openDocument(row.doc_type, undefined, templatePreset(row))} />
      )}
      {showAbout && <AboutDialog tab={showAbout === "news" ? "news" : "about"} onClose={() => setShowAbout(false)} />}
      {askWorkDay && (
        <WorkDateDialog
          current={workDay} lockedUntil={companies[0]?.locked_until} onClose={() => setAskWorkDay(false)}
          onSave={(day) => { setWorkDay(setWorkDate(day)); setAskWorkDay(false); }}
        />
      )}
      {locked && (
        <LockScreen
          user={me.name || me.username} onLogout={onLogout}
          // Dupa o reincarcare cu ecranul blocat listele nu s-au putut citi: pagina se reia de la zero.
          onUnlocked={() => (me.locked ? window.location.reload() : (setLocked(false), bump()))}
        />
      )}
    </Refs.Provider>
  );
}
