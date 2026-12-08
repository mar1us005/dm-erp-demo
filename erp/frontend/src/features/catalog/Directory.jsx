import { rankRows } from "../../lib/search.js";
import React, { useCallback, useEffect, useState } from "react";
import { ContextMenu, longPress } from "../../components/ContextMenu.jsx";
import { Picker } from "../../components/Picker.jsx";
import { Dialog } from "../../components/Dialog.jsx";
import { confirmAction } from "../../components/Confirm.jsx";
import { ITEMS, NO_GROUP, Tree } from "../../components/Tree.jsx";
import { useList } from "../../hooks/useList.js";
import { canCreate, canSee } from "../../layout/menus.js";
import { request } from "../../lib/api.js";
import { columnsFor, useColumns } from "../../lib/columns.js";
import { useRefs } from "../../state/refs.js";
import { ConflictsDialog, SyncButton, SyncSettingsDialog, useCatalogSync } from "./CatalogSync.jsx";
import { BLANK_PARTNER, PartnerFields } from "./PartnerFields.jsx";
import { READ_ONLY } from "./ItemDialog.jsx";
import { BLANK_PRODUCT, ProductFields, productDefaults, useProductLists } from "./ProductFields.jsx";
import { QUICK_FILTERS, countByGroup, footActions, quickFilter, toCsv, groupOptions, listCaption, listTotals, nextRow, nextSort, pickRows, rowActions, sortRows, syncState, unsynced, visibleRows, withValues } from "./directoryActions.js";
import { filterPartners, mergeTargets } from "../partners/clients.js";
import { NewAgent } from "../partners/NewAgent.jsx";
import { OpeningDialog } from "./OpeningDialog.jsx";
import { BulkDialog } from "./BulkDialog.jsx";
import { AutoGroupDialog } from "./AutoGroupDialog.jsx";
import { ProductMovement } from "./ProductMovement.jsx";
import { appZoom } from "../../lib/display.js";
import { capital, COLUMNS, dragLabel, groupBadge, isInside, KINDS, NAME_WIDTH, onecBalance, usePrefs } from "./directoryColumns.jsx";

const SEARCH_FIELDS = ["code", "name", "fiscal_code", "barcode"];

export function Directory({ kind, startNew: askNew }) {
  const refs = useRefs();
  const meta = KINDS[kind];
  const isProducts = kind === "products";
  const showsCost = isProducts && Boolean(refs.me?.areas) && canSee(refs.me, "products");
  const seesSync = Boolean(refs.me?.areas) && canSee(refs.me, "sync1c");
  const canSync = isProducts && seesSync;
  // Unirea dublurilor schimba cui apartin documentele: doar cine tine banii.
  const canMerge = !isProducts && Boolean(refs.me?.areas?.includes("treasury"));
  const lists = useProductLists();
  // Coloanele proprii ale utilizatorului (Setari afisare → Coloane) si cursul implicit (maib), cerut doar daca o formula il foloseste.
  const saved = useColumns();
  const [rates, setRates] = useState(null);
  const wantsRates = columnsFor(saved, kind, { withCost: showsCost, rates: {} }).some((column) => column.usesRates);
  useEffect(() => {
    if (!wantsRates) return;
    request("/api/rates/").then((data) => setRates(data.rates ?? {})).catch(() => setRates({}));
  }, [wantsRates]);
  const own = columnsFor(saved, kind, { withCost: showsCost, rates: rates ?? {} });
  const [prefs, setPrefs] = usePrefs(kind);
  const [group, setGroup] = useState(null);
  const [query, setQuery] = useState("");
  const [showInactive, setShowInactive] = useState(false);
  const [rowId, setRowId] = useState(null);
  const [picked, setPicked] = useState(() => new Set());
  const [menu, setMenu] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const groups = useList(meta.groups);
  // Latimea arborelui se trage de margine si se tine minte.
  const [asideWidth, setAsideWidth] = useState(() => {
    try {
      return Number(localStorage.getItem("dm-aside-width")) || 260;
    } catch {
      return 260;
    }
  });
  const startResize = (event) => {
    event.preventDefault();
    const start = event.clientX;
    const from = asideWidth;
    let last = from;
    const move = (e) => { last = Math.min(520, Math.max(200, from + (e.clientX - start) / appZoom())); setAsideWidth(last); };
    const stop = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", stop);
      try { localStorage.setItem("dm-aside-width", String(last)); } catch { /* doar pentru sesiunea curenta */ }
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", stop);
  };
  const stockOn = Boolean(prefs.stock);
  const costOn = showsCost && prefs.cost;
  const onecOn = Boolean(prefs.onec);
  const issuesOn = !isProducts && Boolean(prefs.issues);
  const quick = isProducts ? prefs.quick ?? "" : "";
  // Nemiscate si Sub minim au nevoie de stoc, chiar daca butonul Stoc e oprit.
  const needsStock = quick === "idle" || quick === "below_min";
  const [everywhere, setEverywhere] = useState(false);
  const params = new URLSearchParams();
  if (stockOn || needsStock) params.set(isProducts ? "stock" : "balance", "1");
  if (onecOn) params.set("onec", "1");
  const query_ = params.toString();
  const list = useList(`${meta.url}${query_ ? `?${query_}` : ""}`, refs.version);
  const text = query.toLowerCase();
  const shown = { stock: stockOn, cost: costOn, onec: onecOn, onecCost: onecOn && showsCost, sync: seesSync };
  const unsyncedOn = canSync && Boolean(prefs.unsynced);
  /* Filtrul vederii: Stoc/Cost = marfa din DM, 1C = soldul contabil, ambele = oricare, plus „Doar diferențe”. */
  // La parteneri butoanele doar adauga coloane; filtrul de stoc/sold este doar la produse.
  const filter = isProducts ? { stock: stockOn, onec: onecOn, diff: stockOn && onecOn && prefs.diff } : { stock: false, onec: false, diff: false };
  const filtering = filter.stock || filter.onec;
  const [debtOn, overOn] = [!isProducts && Boolean(prefs.debt), !isProducts && Boolean(prefs.over)];
  const source = isProducts ? list.rows : filterPartners(list.rows, { debt: debtOn, over: overOn });
  const listed = quickFilter(source.filter((row) => (showInactive || !row.disabled) && (!issuesOn || row.fiscal_issue)), quick);
  const active = unsyncedOn ? unsynced(listed) : listed;
  const fiscalIssues = isProducts ? 0 : list.rows.filter((row) => row.fiscal_issue && !row.disabled).length;
  const inView = everywhere && text ? active : visibleRows(active, filter);
  // Coloanele care nu au nicio valoare in vederea curenta nu ocupa loc.
  const columns = withValues([...COLUMNS[kind], ...own].filter((c) => !c.when || shown[c.when]), inView);
  const counts = countByGroup(inView);
  const treeGroups = groups.rows.map((g) => ({ ...g, count: counts.get(g.id) ?? 0 }));
  const inGroup = group == null || group === NO_GROUP ? null : new Set(groups.rows.filter((g) => isInside(groups.rows, g.id, group)).map((g) => g.id));
  const noGroup = active.filter((row) => row.group == null).length;
  // Cautarea cu motorul comun: greseli iertate, sinonime, cod pe scurt, „sub 3000” si „in stoc” la produse.
  const searchExtra = isProducts ? { priceOf: (row) => row.sale_price, stockOf: (row) => row.stock ?? row.onec_qty } : {};
  const rows = sortRows(
    rankRows(inView, text, SEARCH_FIELDS, searchExtra)
      .filter((row) => (group === NO_GROUP ? row.group == null : inGroup == null || inGroup.has(row.group)))
      .map((row) => (isProducts ? row : { ...row, onec_balance: onecBalance(row) }))
      // Valoarea coloanelor proprii se pune in rand, ca sortarea si exportul sa le vada ca pe celelalte.
      .map((row) => (own.length ? { ...row, ...Object.fromEntries(own.map((column) => [column.key, column.value(row)])) } : row)),
    prefs.sort.key, prefs.sort.dir,
  );
  const hiddenMatches = filtering && !everywhere && text && rows.length === 0
    && rankRows(active, text, SEARCH_FIELDS, searchExtra).length > 0;
  const current = rows.find((row) => row.id === rowId) ?? null;
  const closeMenu = useCallback(() => setMenu(null), []);
  const fail = (e) => setError(e.message);
  const refresh = () => { refs.bump(); groups.reload(); };
  const sync = useCatalogSync(refs.companies?.[0]?.id, canSync, (status, action, manual) => {
    if (action === "check") {
      // Verificarea doar citeste: lista ramane cum e, se schimba doar starea de sus.
      const parts = syncState(status).parts.filter((part) => part.endsWith("în 1C"));
      if (parts.length) setNotice(`Nou în 1C: ${parts.join(", ")}.`);
      else if (manual) setNotice("Nimic nou în 1C.");
      return;
    }
    refresh();
    const done = status.last_job;
    const r = done?.result ?? {};
    if (done?.state === "error") setError(`${action === "send" ? "Trimiterea" : "Citirea din 1C"} nu a mers: ${done.message}`);
    else if (action === "send") setNotice(`Trimis în 1C: ${r.products_sent ?? 0} produse, ${r.partners_sent ?? 0} parteneri.`);
    else if (done) setNotice(`Citit din 1C: ${r.new_products ?? 0} produse noi; trimise ${r.products_sent ?? 0}.`);
    if (status.conflicts.length) setDialog({ type: "conflicts" });
  });
  const setSync = async (url, id, value) => {
    if (!value && !(await confirmAction({
      title: "Nu mai trimiți în 1C?", message: "Modificările de aici nu mai pleacă în 1C până când pornești din nou trimiterea.", confirm: "Nu mai trimite",
    }))) return;
    try {
      await request(`${url}${id}/`, { method: "PATCH", body: { sync_1c: value } });
      refresh();
      sync.load();
    } catch (e) {
      fail(e);
    }
  };
  const chosen = (row) => (picked.has(row.id) && picked.size > 1 ? [...picked] : [row.id]);

  /* Stoc, Cost si 1C adauga coloanele lor. Cost porneste si Stoc; oprind Stoc se opreste si Cost. */
  const toggleStock = () => setPrefs((p) => ({ ...p, stock: !p.stock, cost: p.stock ? false : p.cost, diff: p.stock ? false : p.diff }));
  const toggleCost = () => setPrefs((p) => ({ ...p, cost: !p.cost, stock: p.cost ? p.stock : true }));
  const toggleOnec = () => setPrefs((p) => ({ ...p, onec: !p.onec, diff: p.onec ? false : p.diff }));
  const toggleOnly = (key) => () => setPrefs((p) => ({ ...p, [key]: !p[key] }));
  // „Doar diferențele” compara stocul din DM cu cel din 1C, deci porneste ambele coloane.
  const toggleDiff = () => setPrefs((p) => (p.stock && p.onec ? { ...p, diff: !p.diff } : { ...p, stock: true, onec: true, diff: true }));
  const sortBy = (key) => setPrefs((p) => ({ ...p, sort: nextSort(p.sort, key) }));

  /* Fereastra: nou, redactare, copie. */
  const openForm = (mode, form, row = null) => {
    setError("");
    const titles = {
      new: `${capital(meta.one)} nou`,
      edit: row ? `${row.code ? `${row.code} · ` : ""}${row.name}` : "",
      copy: `Copie după ${row?.code || row?.name || ""}`,
    };
    setDialog({ type: "form", mode, id: mode === "edit" ? row.id : null, form, initial: form, row, title: titles[mode] });
  };
  const proposeCode = async () => {
    if (!isProducts) return;
    try {
      const next = await request("/api/product-code/");
      setDialog((d) => (d?.type === "form" && !d.form.code
        ? { ...d, form: { ...d.form, code: next.code }, initial: { ...d.initial, code: next.code } }
        : d));
    } catch {
      // Fara cod propus, serverul il genereaza la salvare.
    }
  };
  const startNew = (chosen = group) => {
    const inGroup = chosen === NO_GROUP ? null : chosen;
    // Agentul nou porneste de la codul fiscal: datele vin de la SFS, iar fisa se deschide gata completata.
    if (!isProducts) { setError(""); setDialog({ type: "new-agent", group: inGroup }); return; }
    openForm("new", { ...BLANK_PRODUCT, ...productDefaults(lists), group: inGroup });
    proposeCode();
  };
  const clean = (row) => {
    const form = { ...row, credit_limit: row.credit_limit ?? "" };
    READ_ONLY.forEach((field) => delete form[field]);
    return form;
  };
  const startEdit = (row) => openForm("edit", clean(row), row);
  const startCopy = (row) => {
    const copy = { ...clean(row), code: "", barcode: "", disabled: false };
    if (!isProducts) Object.assign(copy, { fiscal_code: "", accounts: [] });
    openForm("copy", copy, row);
    proposeCode();
  };
  const setForm = (form) => setDialog((d) => ({ ...d, form }));
  const save = async (event) => {
    event.preventDefault();
    const body = { ...dialog.form };
    if (dialog.mode === "edit" && dialog.row?.in_1c && !(await confirmAction({
      title: "Salvezi modificările?", message: `${meta.the} este în 1C. Modificările pleacă și acolo la următoarea sincronizare.`, confirm: "Salvează",
    }))) return;
    if (!isProducts) {
      body.credit_limit = body.credit_limit === "" ? null : body.credit_limit;
      delete body.kindTouched;
      delete body.iban;
    }
    try {
      const saved = await request(dialog.id ? `${meta.url}${dialog.id}/` : meta.url, { method: dialog.id ? "PATCH" : "POST", body });
      setDialog(null);
      setRowId(saved.id);
      setPicked(new Set([saved.id]));
      refresh();
    } catch (e) {
      fail(e);
    }
  };

  /* Actiuni pe rand. */
  const setInactive = async (row, disabled) => {
    try {
      await request(`${meta.url}${row.id}/`, { method: "PATCH", body: { disabled } });
      setDialog(null);
      refresh();
    } catch (e) {
      fail(e);
    }
  };
  const askRemove = (row) => {
    setError("");
    setDialog(row.in_1c
      ? { type: "inactive", row, message: `${meta.the} este deja în 1C, deci nu se șterge. Dispare din alegerea în documente, istoria rămâne.` }
      : { type: "delete", row });
  };
  const remove = async (row) => {
    try {
      await request(`${meta.url}${row.id}/`, { method: "DELETE" });
      setDialog(null);
      setRowId(null);
      setPicked(new Set());
      refresh();
    } catch (e) {
      setDialog({ type: "inactive", row, message: e.message });
    }
  };
  const moveItems = async (ids, target) => {
    try {
      const result = await request(`${meta.url}move/`, { method: "POST", body: { ids, group: target ?? null } });
      const where = target ? groups.rows.find((g) => g.id === target)?.name : "fără grupă";
      setDialog(null);
      setNotice(`${result.moved === 1 ? `1 ${meta.one} mutat` : `${result.moved} ${meta.many} mutate`} în „${where}”.`);
      refresh();
    } catch (e) {
      fail(e);
    }
  };
  const moveGroup = async (id, parent) => {
    if (parent === NO_GROUP) return;
    const moved = groups.rows.find((g) => g.id === id);
    const target = groups.rows.find((g) => g.id === parent);
    if (!(await confirmAction({
      title: "Muți grupa?", message: `„${moved?.name ?? ""}” devine ${target ? `subgrupa lui „${target.name}”` : "grupă principală"}, cu tot ce e în ea.${moved?.in_1c ? " Dosarul se mută și în 1C." : ""}`,
      confirm: "Mută grupa",
    }))) return;
    try {
      await request(`${meta.groups}${id}/`, { method: "PATCH", body: { parent } });
      groups.reload();
    } catch (e) {
      fail(e);
    }
  };
  const copyCode = (row) => navigator.clipboard?.writeText(row.code || row.fiscal_code || row.name);
  const exportRows = () => {
    const blob = new Blob([toCsv(columns, rows)], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `${isProducts ? "produse" : "parteneri"}-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  const handlers = {
    startNew, startEdit, startCopy, askRemove, setInactive, copyCode,
    card: isProducts ? refs.actions?.productCard : refs.actions?.clientCard,
    movement: isProducts ? (row) => setDialog({ type: "movement", row }) : null,
    bulk: isProducts && showsCost ? (row) => setDialog({ type: "bulk", ids: chosen(row) }) : null,
    move: (row) => {
      const ids = chosen(row);
      setDialog({ type: "move", ids, label: ids.length > 1 ? `${ids.length} ${meta.many}` : row.name, target: row.group ?? "" });
    },
  };

  /* Grupe. */
  const saveGroup = async (event) => {
    event.preventDefault();
    const { id, name, parent, in_1c: in1c } = dialog;
    const onec = isProducts ? { in_1c: Boolean(in1c) } : {};
    try {
      await request(id ? `${meta.groups}${id}/` : meta.groups, { method: id ? "PATCH" : "POST", body: id ? { name, ...onec } : { name, parent, ...onec } });
      setDialog(null);
      groups.reload();
    } catch (e) {
      fail(e);
    }
  };
  const removeGroup = async (target) => {
    if (!(await confirmAction({
      title: "Ștergi grupa?", message: `„${target.name}” se șterge definitiv. Merge doar dacă grupa e goală.`, confirm: "Șterge grupa", danger: true,
    }))) return;
    try {
      await request(`${meta.groups}${target.id}/`, { method: "DELETE" });
      if (group === target.id) setGroup(null);
      groups.reload();
    } catch (e) {
      fail(e);
    }
  };
  const inactiveItem = { label: showInactive ? "Ascunde inactivele" : "Arată inactivele", onSelect: () => setShowInactive((v) => !v) };

  /* Bara de sus: filtrele si lucrurile rare stau in doua meniuri, deschise sub butonul lor. */
  const openMenu = (event, items) => {
    const box = event.currentTarget.getBoundingClientRect();
    setMenu({ x: box.left, y: box.bottom + 4, items });
  };
  const quickLabel = QUICK_FILTERS.find(([key]) => key === quick)?.[1];
  const chips = [
    quick && { label: quickLabel, clear: () => setPrefs((p) => ({ ...p, quick: "" })) },
    filter.diff && { label: "Doar diferențele față de 1C", clear: toggleDiff },
    unsyncedOn && { label: "Nesincronizate cu 1C", clear: toggleOnly("unsynced") },
    debtOn && { label: "Cu datorii", clear: toggleOnly("debt") },
    overOn && { label: "Peste limita de credit", clear: toggleOnly("over") },
    issuesOn && { label: "Coduri fiscale de verificat", clear: toggleOnly("issues") },
    showInactive && { label: isProducts ? "Cu inactive" : "Cu inactivi", clear: () => setShowInactive(false) },
  ].filter(Boolean);
  const filterItems = () => [
    ...(isProducts
      ? [
        ...QUICK_FILTERS.map(([key, label]) => ({ label, checked: quick === key, onSelect: () => setPrefs((p) => ({ ...p, quick: key })) })),
        "-",
        { label: "Doar diferențele față de 1C", checked: Boolean(filter.diff), onSelect: toggleDiff },
        ...(canSync ? [{ label: "Doar nesincronizate cu 1C", checked: unsyncedOn, onSelect: toggleOnly("unsynced") }] : []),
      ]
      : [
        { label: "Cu datorii către noi", checked: debtOn, onSelect: toggleOnly("debt") },
        { label: "Peste limita de credit", checked: overOn, onSelect: toggleOnly("over") },
        ...(fiscalIssues > 0 || issuesOn ? [{ label: `Coduri fiscale de verificat · ${fiscalIssues}`, checked: issuesOn, onSelect: toggleOnly("issues") }] : []),
      ]),
    "-",
    { label: isProducts ? "Arată și inactivele" : "Arată și inactivii", checked: showInactive, onSelect: () => setShowInactive((v) => !v) },
  ];
  const moreItems = () => [
    ...(rows.length ? [{ label: "Exportă lista în Excel", onSelect: exportRows }, "-"] : []),
    { label: "Grupă nouă", onSelect: () => { setError(""); setDialog({ type: "group", name: "", parent: null, in_1c: false }); } },
    ...(isProducts && showsCost ? [{ label: "Organizează categoriile…", onSelect: () => setDialog({ type: "autogroup" }) }] : []),
    ...(isProducts && canSync && canCreate(refs.me, "inventory") ? ["-", { label: "Sold inițial de stoc din 1C…", onSelect: () => setDialog({ type: "opening" }) }] : []),
  ];
  const groupMenu = (event, target) => {
    event.preventDefault();
    setGroup(target?.id ?? null);
    setMenu({
      x: event.clientX, y: event.clientY,
      items: [
        { label: `${capital(meta.one)} nou aici`, keys: "Insert", onSelect: () => startNew(target?.id ?? null) },
        // Subgrupa porneste cu aceeasi alegere 1C ca parintele.
        { label: target ? "Subgrupă nouă" : "Grupă nouă", onSelect: () => { setError(""); setDialog({ type: "group", name: "", parent: target?.id ?? null, in_1c: Boolean(target?.in_1c) }); } },
        ...(target ? [
          ...(canSync ? [
            { label: target.in_1c ? "Nu mai ține grupa în 1C" : "Ține grupa și în 1C", onSelect: () => setGroupIn1c(target, !target.in_1c) },
            { label: target.sync_1c === false ? "Trimite din nou produsele grupei în 1C" : "Nu trimite produsele grupei în 1C", onSelect: () => setSync(meta.groups, target.id, target.sync_1c === false) },
          ] : []),
          { label: "Redenumește grupa", onSelect: () => { setError(""); setDialog({ type: "group", id: target.id, name: target.name, in_1c: target.in_1c }); } },
          { label: "Șterge grupa", danger: true, onSelect: () => removeGroup(target) }] : []),
        ...(isProducts && showsCost ? ["-", { label: "Grupează automat produsele fără grupă…", onSelect: () => setDialog({ type: "autogroup" }) }] : []),
        "-",
        inactiveItem,
      ],
    });
  };
  const setGroupIn1c = async (target, value) => {
    if (!(await confirmAction(value
      ? { title: "Ții grupa și în 1C?", message: `„${target.name}” devine dosar în 1C la următoarea sincronizare, iar produsele ei se mută acolo.`, confirm: "Creează în 1C" }
      : { title: "Nu mai ții grupa în 1C?", message: `„${target.name}” rămâne doar în DM; în 1C produsele ei trec în cel mai apropiat dosar sincronizat de deasupra.`, confirm: "Doar în DM" }))) return;
    try {
      await request(`${meta.groups}${target.id}/`, { method: "PATCH", body: { in_1c: value } });
      groups.reload();
      sync.load?.();
    } catch (e) {
      fail(e);
    }
  };

  /* Selectie, meniu si taste. */
  const clickRow = (event, row) => {
    setPicked((set) => pickRows(rows, set, rowId, row.id, { ctrl: event.ctrlKey || event.metaKey, shift: event.shiftKey }));
    if (!event.shiftKey) setRowId(row.id);
  };
  const rowMenu = (event, row) => {
    event.preventDefault();
    if (!picked.has(row.id)) setPicked(new Set([row.id]));
    setRowId(row.id);
    const syncItem = canSync && row.sync !== undefined
      ? [{ label: row.sync_1c === false ? "Trimite în 1C" : "Nu trimite în 1C", onSelect: () => setSync(meta.url, row.id, row.sync_1c === false) }]
      : [];
    const mergeItem = canMerge ? [{ label: "Unește în alt agent…", onSelect: () => { setError(""); setDialog({ type: "merge", row, target: "" }); } }] : [];
    // Document nou pornit de aici: cu agentul ales sau cu produsul pe primul rand.
    const start = (code) => refs.openDocument(code, undefined, isProducts
      ? { lines: [{ product: row.id, qty: "1", price: code === "invoice" ? String(Number(row.sale_price ?? 0)) : "0", vat_rate: String(Number(row.vat_rate ?? 20)) }] }
      : { partner: row.id });
    const newItems = row.disabled ? [] : [["invoice", isProducts ? "Factură nouă cu acest produs" : "Factură nouă pentru acest agent"], ["receipt", isProducts ? "Intrare nouă cu acest produs" : "Intrare nouă de la acest agent"]]
      .filter(([code]) => canCreate(refs.me, code)).map(([code, label]) => ({ label, onSelect: () => start(code) }));
    setMenu({ x: event.clientX, y: event.clientY, items: [...rowActions(row, handlers, { isProducts }), ...mergeItem, ...(newItems.length ? ["-", ...newItems] : []), "-", ...syncItem, inactiveItem] });
  };
  const emptyMenu = (event) => {
    if (event.target.closest?.("tbody tr, input, button, select")) return;
    groupMenu(event, groups.rows.find((g) => g.id === group) ?? null);
  };
  const menuFromKeyboard = () => {
    if (!current) return;
    const box = document.querySelector(`[data-row="${current.id}"]`)?.getBoundingClientRect();
    rowMenu({ clientX: (box?.left ?? 200) + 40, clientY: box?.bottom ?? 200, preventDefault() {} }, current);
  };
  const keys = (event) => {
    if (dialog || menu) return;
    // Din cautare, sagetile, Enter si Insert lucreaza pe lista; restul tastelor raman ale campului.
    const inSearch = event.target.matches?.('input[type="search"]');
    if (inSearch ? !["ArrowDown", "ArrowUp", "Enter", "Insert"].includes(event.key) : event.target.closest("input, select, textarea, button")) return;
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step) {
      event.preventDefault();
      const next = nextRow(rows, rowId, step);
      setRowId(next);
      setPicked(new Set(next == null ? [] : [next]));
      return;
    }
    if (event.key === "a" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      setPicked(new Set(rows.map((r) => r.id)));
      return;
    }
    const act = {
      Insert: () => startNew(),
      F9: () => current && startCopy(current),
      F6: () => current && isProducts && setDialog({ type: "movement", row: current }),
      F2: () => current && startEdit(current),
      Enter: () => current && startEdit(current),
      Delete: () => current && askRemove(current),
      ContextMenu: menuFromKeyboard,
    }[event.key] ?? (event.key === "F10" && event.shiftKey ? menuFromKeyboard : null);
    if (act) {
      event.preventDefault();
      act();
    }
  };
  const dragRow = (event, row) => {
    const ids = picked.has(row.id) ? [...picked] : [row.id];
    if (!picked.has(row.id)) { setPicked(new Set([row.id])); setRowId(row.id); }
    event.dataTransfer.setData(ITEMS, JSON.stringify(ids));
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setDragImage(dragLabel(ids.length, meta), 16, 16);
  };

  /* Unirea unei dubluri in partenerul pastrat: documentele si decontarile trec la el, dublura ramane inactiva. */
  const mergeInto = async () => {
    const keep = list.rows.find((row) => String(row.id) === String(dialog.target));
    if (!keep || !(await confirmAction({
      title: "Unești agenții?", confirm: "Unește", danger: true,
      message: `Tot ce are „${dialog.row.name}” (documente, decontări, contracte, conturi, contacte) trece la „${keep.name}”. „${dialog.row.name}” rămâne inactiv. Nu se poate anula.`,
    }))) return;
    try {
      await request(`${meta.url}${keep.id}/merge/`, { method: "POST", body: { duplicate: dialog.row.id } });
      setDialog(null);
      setNotice(`„${dialog.row.name}” a fost unit în „${keep.name}”.`);
      refresh();
    } catch (e) {
      fail(e);
    }
  };
  // Cerut din alt ecran (de exemplu din factura): se deschide direct formularul de partener nou.
  useEffect(() => {
    if (askNew && Date.now() - askNew < 5000) startNew(null);
  }, [askNew]);  

  useEffect(() => {
    if (!notice) return undefined;
    const timer = setTimeout(() => setNotice(""), 4000);
    return () => clearTimeout(timer);
  }, [notice]);

  const dirty = dialog?.type === "form" && JSON.stringify(dialog.form) !== JSON.stringify(dialog.initial);
  const subtitle = {
    new: "După salvare se trimite în 1C la sincronizare.",
    copy: "Câmpurile sunt preluate. Verifică denumirea și salvează.",
    edit: dialog?.row?.in_1c ? "Este în 1C. Modificările pleacă la sincronizare." : "Încă nu este în 1C. Se trimite la sincronizare.",
  };
  const cancel = <button type="button" onClick={() => setDialog(null)}>Anulează</button>;
  const chosenRows = rows.filter((row) => picked.has(row.id));
  const foot = footActions(chosenRows, handlers);
  const arrow = (key) => (prefs.sort.key === key ? (prefs.sort.dir === "asc" ? " ↑" : " ↓") : "");

  return (
    <section className="split" onKeyDown={keys} style={{ "--aside": `${asideWidth}px` }}>
      <aside>
        <Tree
          groups={treeGroups}
          selected={group}
          onSelect={setGroup}
          rootTitle={meta.root}
          onContextMenu={groupMenu}
          onDropItems={(target, ids) => moveItems(ids, target === NO_GROUP ? null : target)}
          onDropGroup={moveGroup}
          badge={isProducts ? groupBadge : undefined}
          extra={{ id: NO_GROUP, title: "Fără grupă", count: noGroup }}
          storageKey={`dm-tree-${kind}`}
        />
        <span className="aside-grip" role="separator" aria-orientation="vertical" aria-label="Lățimea arborelui" onMouseDown={startResize} />
      </aside>
      <div className="content" onContextMenu={emptyMenu}>
        <div className="tools">
          <button type="button" className="primary" onClick={() => startNew()} title="Insert">{isProducts ? "Produs nou" : "Agent nou"}</button>
          <input
            type="search"
            aria-label="Caută"
            autoFocus
            placeholder={isProducts ? "Caută după cod sau denumire" : "Caută după denumire sau cod fiscal"}
            value={query}
            onChange={(e) => { setQuery(e.target.value); if (!e.target.value) setEverywhere(false); }}
          />
          {chips.map((chip) => (
            <span key={chip.label} className="filter-chip">
              {chip.label}
              <button type="button" aria-label={`Scoate filtrul: ${chip.label}`} title="Scoate filtrul" onClick={chip.clear}>×</button>
            </span>
          ))}
          <button type="button" className="menu-button" aria-haspopup="menu" onClick={(e) => openMenu(e, filterItems())}>Filtre</button>
          <div className="toggles" role="group" aria-label="Coloane">
            {isProducts ? (
              <>
                <button type="button" className="toggle" aria-pressed={stockOn} onClick={toggleStock} title="Stocul din DM: pe stoc, rezervat, disponibil">Stoc</button>
                {showsCost && <button type="button" className="toggle" aria-pressed={Boolean(costOn)} onClick={toggleCost} title="Costul mediu și ultima intrare">Cost</button>}
                <button type="button" className="toggle" aria-pressed={onecOn} onClick={toggleOnec} title="Cantitatea și costul cu TVA din contabilitatea 1C">1C</button>
              </>
            ) : (
              <>
                <button type="button" className="toggle" aria-pressed={stockOn} onClick={toggleOnly("stock")} title="Cum a lucrat cu noi (client, furnizor) și limita de credit">Detalii</button>
                <button type="button" className="toggle" aria-pressed={onecOn} onClick={toggleOnly("onec")} title="Datoriile din contabilitatea 1C (221 și 521)">1C</button>
              </>
            )}
          </div>
          <button type="button" className="icon-button" aria-haspopup="menu" aria-label="Mai multe" title="Mai multe" onClick={(e) => openMenu(e, moreItems())}>⋯</button>
          {canSync && <SyncButton sync={sync} onSettings={() => setDialog({ type: "sync-settings" })} onConflicts={() => setDialog({ type: "conflicts" })} />}
          {notice && <span className="notice-inline" role="status">{notice}</span>}
        </div>
        {(error || list.error || sync.error) && !dialog && <p className="error" role="alert">{error || list.error || sync.error}</p>}
        {isProducts && onecOn && sync.status && (
          <p className="muted list-note">
            Din contabilitatea 1C (contul 217), la ultima sincronizare. Roșu = cantitatea diferă de stocul din DM.
          </p>
        )}
        {!isProducts && onecOn && (
          <p className="muted list-note">Soldul din contabilitatea 1C la ultima sincronizare: pozitiv, partenerul ne datorează; negativ (roșu), îi datorăm noi.</p>
        )}
        <div className="scroll directory-list" tabIndex={0}>
          <table style={{ minWidth: `${columns.reduce((sum, c) => sum + (parseInt(c.width, 10) || NAME_WIDTH), 0)}px` }}>
            <colgroup>{columns.map((c) => <col key={c.key} style={c.width ? { width: c.width } : undefined} />)}</colgroup>
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c.key} className={c.num ? "num" : ""} aria-sort={prefs.sort.key === c.key ? (prefs.sort.dir === "asc" ? "ascending" : "descending") : "none"}>
                    <button type="button" className="sort" onClick={() => sortBy(c.key)}>{c.title}{arrow(c.key)}</button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr
                  key={p.id}
                  data-row={p.id}
                  className={[picked.has(p.id) && "picked", p.disabled && "inactive"].filter(Boolean).join(" ")}
                  draggable
                  onDragStart={(e) => dragRow(e, p)}
                  onClick={(e) => clickRow(e, p)}
                  onDoubleClick={() => startEdit(p)}
                  onContextMenu={(e) => { e.stopPropagation(); rowMenu(e, p); }}
                  {...longPress((e) => rowMenu(e, p))}
                >
                  {columns.map((c) => <td key={c.key} className={c.num ? "num" : ""}>{c.render ? c.render(p) : p[c.key]}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
          {rows.length === 0 && (hiddenMatches ? (
            <p className="muted empty">
              Nu este în lista {filter.onec && !filter.stock ? "cu sold în 1C" : "de pe stoc"}.{" "}
              <button type="button" className="link" onClick={() => setEverywhere(true)}>Caută în tot nomenclatorul</button>
            </p>
          ) : filter.stock && !filter.onec && !text && !quick ? (
            <p className="muted empty">
              Nu există marfă pe stoc în DM.{" "}
              {canSync && canCreate(refs.me, "inventory")
                ? <button type="button" className="link" onClick={() => setDialog({ type: "opening" })}>Creează soldul inițial din 1C</button>
                : "Stocul apare după prima intrare sau inventariere."}
            </p>
          ) : <p className="muted empty">Nimic găsit cu filtrele de acum. Schimbă căutarea sau grupa, ori adaugă {meta.one} nou (Insert sau clic dreapta).</p>)}
        </div>
        <div className="list-foot">
          <p className="muted">
            {everywhere && text ? `${rows.length} ${meta.many} în tot nomenclatorul` : listCaption(rows.length, filter, meta.many)}
            {isProducts && listTotals(rows, filter, showsCost).map((part) => ` · ${part}`)}
          </p>
          {foot.length > 0 && (
            <div className="selection-bar" role="toolbar" aria-label="Acțiuni pe ce ai ales">
              <span className="selection-name" title={chosenRows.length > 1 ? "Le poți și trage pe o grupă din stânga" : chosenRows[0].name}>
                {chosenRows.length > 1 ? `${chosenRows.length} alese` : chosenRows[0].name}
              </span>
              {foot.map((item) => (
                <button key={item.label} type="button" className={item.danger ? "link danger" : "link"} title={item.keys} onClick={item.onSelect}>{item.label}</button>
              ))}
            </div>
          )}
        </div>
      </div>

      {menu && <ContextMenu {...menu} onClose={closeMenu} />}

      {dialog?.type === "conflicts" && <ConflictsDialog sync={sync} onClose={() => setDialog(null)} onResolved={refresh} />}
      {dialog?.type === "movement" && <ProductMovement product={dialog.row} onClose={() => setDialog(null)} />}
      {dialog?.type === "autogroup" && <AutoGroupDialog onClose={() => setDialog(null)} onDone={refresh} />}
      {dialog?.type === "bulk" && <BulkDialog ids={dialog.ids} onClose={() => setDialog(null)} onDone={refresh} />}
      {dialog?.type === "opening" && <OpeningDialog onClose={() => setDialog(null)} />}
      {dialog?.type === "sync-settings" && <SyncSettingsDialog sync={sync} onClose={() => setDialog(null)} onChanged={refresh} />}

      {dialog?.type === "form" && (
        <Dialog
          title={dialog.title}
          subtitle={subtitle[dialog.mode]}
          onClose={() => setDialog(null)}
          dirty={dirty}
          footer={(
            <>
              {!isProducts && dialog.mode === "edit" && handlers.card && (
                <button type="button" onClick={() => { const row = dialog.row; setDialog(null); handlers.card(row); }} title="Decontările, documentele și contractele agentului">Plăți și documente</button>
              )}
              <span className="spacer" />
              {cancel}<button className="primary" form="directory-form">Salvează</button>
            </>
          )}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <form id="directory-form" className="grid" onSubmit={save}>
            {isProducts
              ? <ProductFields form={dialog.form} setForm={setForm} lists={lists} />
              : (
                <PartnerFields
                  form={dialog.form} setForm={setForm} setError={setError} code1c={dialog.mode === "edit" ? dialog.row?.code_1c : ""}
                  partnerId={dialog.mode === "edit" ? dialog.id : null} others={list.rows} onOpenExisting={startEdit}
                />
              )}
          </form>
        </Dialog>
      )}

      {dialog?.type === "delete" && (
        <Dialog
          title={`Ștergi ${meta.one}ul?`}
          size="small"
          onClose={() => setDialog(null)}
          footer={<>{cancel}<button type="button" className="danger" onClick={() => remove(dialog.row)}>Șterge</button></>}
        >
          <p>„{dialog.row.name}” se șterge definitiv. Merge doar dacă nu apare în niciun document.</p>
        </Dialog>
      )}

      {dialog?.type === "inactive" && (
        <Dialog
          title="Marchezi ca inactiv?"
          size="small"
          onClose={() => setDialog(null)}
          footer={<>{cancel}<button type="button" className="primary" onClick={() => setInactive(dialog.row, true)}>Marchează ca inactiv</button></>}
        >
          <p>{dialog.message}</p>
        </Dialog>
      )}

      {dialog?.type === "new-agent" && (
        <NewAgent
          others={list.rows}
          onClose={() => setDialog(null)}
          onOpenExisting={startEdit}
          onStart={(values) => openForm("new", { ...BLANK_PARTNER, group: dialog.group, ...values })}
        />
      )}

      {dialog?.type === "merge" && (
        <Dialog
          title="Unește în alt agent"
          subtitle={`Dublura: ${dialog.row.name}`}
          size="small"
          onClose={() => setDialog(null)}
          footer={<>{cancel}{dialog.target && <button type="button" className="danger" onClick={mergeInto}>Unește</button>}</>}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <label>Agentul care rămâne
            <Picker
              label="Agentul care rămâne" value={dialog.target} onChange={(id) => setDialog({ ...dialog, target: id ?? "" })}
              options={mergeTargets(list.rows, dialog.row).map((row) => ({ value: row.id, label: row.name, hint: row.fiscal_code }))}
            />
          </label>
          <p className="muted">Documentele, decontările, contractele, conturile și contactele dublurii trec la agentul ales. Dublura rămâne în listă ca inactivă, cu legătura ei din 1C.</p>
        </Dialog>
      )}

      {dialog?.type === "move" && (
        <Dialog
          title="Mută în grupa"
          subtitle={dialog.label}
          size="small"
          onClose={() => setDialog(null)}
          footer={<>{cancel}<button type="button" className="primary" onClick={() => moveItems(dialog.ids, dialog.target || null)}>Mută</button></>}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <label>Grupa
            <select value={dialog.target ?? ""} onChange={(e) => setDialog({ ...dialog, target: e.target.value ? Number(e.target.value) : "" })}>
              <option value="">Fără grupă</option>
              {groupOptions(groups.rows).map((g) => <option key={g.id} value={g.id}>{"   ".repeat(g.depth)}{g.name}</option>)}
            </select>
          </label>
          <p className="muted">Mai repede: alege rândurile și trage-le pe grupa din stânga.</p>
        </Dialog>
      )}

      {dialog?.type === "group" && (
        <Dialog
          title={dialog.id ? "Redenumește grupa" : dialog.parent ? "Subgrupă nouă" : "Grupă nouă"}
          subtitle={dialog.parent && !dialog.id ? `În „${groups.rows.find((g) => g.id === dialog.parent)?.name ?? ""}”` : undefined}
          size="small"
          onClose={() => setDialog(null)}
          footer={<>{cancel}<button className="primary" form="group-form">Salvează</button></>}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <form id="group-form" onSubmit={saveGroup}>
            <label>Denumire<input data-autofocus value={dialog.name} onChange={(e) => setDialog({ ...dialog, name: e.target.value })} required /></label>
            {isProducts && canSync && (
              <label className="switch">
                <input type="checkbox" role="switch" checked={Boolean(dialog.in_1c)} onChange={(e) => setDialog({ ...dialog, in_1c: e.target.checked })} />
                <span className="track" aria-hidden="true"><span className="thumb" /></span>
                <span>{dialog.id ? "Ține grupa și în 1C" : "Creează și în 1C"}</span>
              </label>
            )}
          </form>
          {isProducts && canSync && (
            <p className="muted">
              {dialog.in_1c
                ? "Devine dosar în 1C la următoarea sincronizare; produsele ei se mută acolo."
                : "Rămâne doar în DM; în 1C produsele stau în cel mai apropiat dosar sincronizat de deasupra."}
            </p>
          )}
          <p className="muted">O grupă trasă peste alta devine subgrupa ei.</p>
        </Dialog>
      )}
    </section>
  );
}
