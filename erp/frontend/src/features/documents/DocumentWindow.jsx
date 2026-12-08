import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { OpenInvoices } from "./OpenInvoices.jsx";
import { DateInput } from "../../components/DateInput.jsx";
import { workDate } from "../../lib/workDate.js";
import { setGuard } from "../../lib/closeGuards.js";
import { markDirty } from "../../lib/windows.js";
import { findLine, matchPasted, parsePasted, pickLines, removeLines } from "../../lib/docLines.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { copyText } from "../../lib/tableMenu.js";
import { DocHistory } from "./DocHistory.jsx";
import { DocPostings } from "./DocPostings.jsx";
import { InvoiceFlow, OnecSummary } from "./InvoiceFlow.jsx";
import { canSee } from "../../layout/menus.js";
import { useList } from "../../hooks/useList.js";
import { SELLING, gridPrice, leiPrice, priceCurrency, useClientGrid } from "../catalog/prices.js";
import { downloadFile, request } from "../../lib/api.js";
import { Stamp } from "./Stamp.jsx";
import { STATUS } from "./status.js";
import { money, parseSerials } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { Picker } from "../../components/Picker.jsx";
import { clientWarning } from "../partners/clients.js";
import { BLANK_LINE, FLOW_TYPES, IN_CURRENCY, STARTS_EMPTY, accountCurrencies, lineBody, plain, text } from "./documentModel.js";
import { AskCard, PayingCard } from "./DocumentPanels.jsx";

import { confirmAction } from "../../components/Confirm.jsx";
import { ContextMenu } from "../../components/ContextMenu.jsx";
import { realWarehouses } from "../setup/Warehouses.jsx";
import { OPTIONAL_COLUMNS, TradeLines } from "./TradeLines.jsx";
import { QuoteLines } from "./QuoteLines.jsx";
import { QuoteRule } from "./QuoteRule.jsx";
import { fillMarket, missingStock, percentOf, quoteLine, quoteRow, refreshMarket, sortLines, specialFrom } from "./quoteLines.js";
import { CompetitorDialog } from "../catalog/Competitors.jsx";
import { columnsFor, useColumns } from "../../lib/columns.js";
import { InvoiceMoney, OriginalDocument, ReceiptCosts, Transport, originalGap } from "./DocumentDetails.jsx";
import { costRows, costsTotal } from "./receiptCosts.js";
import { docTotals, foreignNote, moveLine, panelWidth, priceFromCost, proposedContract, unitCost } from "./lines.js";
import { RatePicker, useRateDay } from "../rates/RatePicker.jsx";
import { MANUAL, defaultRateType, rateOf } from "../rates/rateTypes.js";
import { PartnerDialog, ProductDialog } from "./Nomenclator.jsx";
import { AccountingDialog } from "./Accounting.jsx";
import { checkSerials, serialLines, serialStates } from "./serialChecks.js";
import { averagePrice, costsFrom, hasCosts, prefill } from "./serialCosts.js";
import { SerialCosts, SerialMargins } from "./SerialCosts.jsx";

/* Coloanele care nu ajung pe oferta si pe contul tiparit: garantia si nota de rand. */
const QUOTE_HIDDEN = ["warranty", "note"];
const QUOTES = ["offer", "proforma"];
/* Contul de plata nou e valabil 3 zile, ca pe forma tiparita; data se poate schimba. */
export const plusDays = (iso, days) => {
  const day = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(day.getTime())) return "";
  day.setUTCDate(day.getUTCDate() + days);
  return day.toISOString().slice(0, 10);
};

/* Tipar document: antet, panou client, file, linii, panou serii, butoane jos. */
/* preset: valori de pornire pentru un document nou, de exemplu plata unei intrari aleasa din jurnal. */
export function DocumentWindow({ docType, docId, preset, onClose, onTitle, guardKey }) {
  const refs = useRefs();
  const type = refs.types.find((t) => t.code === docType);
  const [doc, setDoc] = useState(null);
  const [form, setForm] = useState({ company: "", partner: "", contract: "", warehouse: "", to_warehouse: "", money_account: "", to_money_account: "", category: "", date: workDate(), due_date: "", note: "", total: "", seller: "", currency: "MDL", amount_currency: "", rate: "", rate_manual: false, rate_type: "", details: {}, ...(docId ? {} : preset) });
  const isTransfer = docType === "transfer";
  /* Reevaluarea costului: seriile (sau cantitatea) trec la un cost nou. Fara partener, ca transferul. */
  const isRevaluation = docType === "revaluation";
  const isMoneyMove = docType === "money_move";
  const margins = doc?.margins ?? null;
  const isInventory = docType === "inventory";
  const isAssembly = docType === "assembly" || docType === "disassembly";
  const hasPartner = !isTransfer && !isMoneyMove && !isInventory && !isAssembly && !isRevaluation;
  /* Intrari, iesiri, oferte, retururi: randuri cu pret, TVA si reducere, ca in TN. */
  const isTrade = Boolean(type?.uses_lines) && !isTransfer && !isInventory && !isAssembly && !isRevaluation;
  const isReceipt = docType === "receipt";
  const isInvoice = docType === "invoice";
  /* Oferta si contul de plata nu misca stocul si nici datoria: se inregistreaza singure la tipar si la pasul urmator. */
  const isQuote = docType === "offer" || docType === "proforma";
  /* La asamblare randurile noi sunt componente; la dezasamblare, piese rezultate. */
  const newLine = () => ({ ...BLANK_LINE, ...(docType === "revaluation" ? { vat_rate: "0" } : {}), ...(isAssembly ? { role: docType === "assembly" ? "consume" : "produce", vat_rate: "0" } : {}) });
  const [scanText, setScanText] = useState("");
  const [paying, setPaying] = useState(null);
  const [lines, setLines] = useState(!docId && preset?.lines ? preset.lines.map((line) => ({ ...BLANK_LINE, ...line })) : STARTS_EMPTY.includes(docType) ? [] : [docType === "disassembly" ? { ...BLANK_LINE, role: "consume", vat_rate: "0" } : docType === "assembly" ? { ...BLANK_LINE, role: "consume", vat_rate: "0" } : { ...BLANK_LINE }]);
  const [picked, setPicked] = useState(0);
  const [tab, setTab] = useState("lines");
  // Drumul facturii sau al intrarii pana in 1C; se reciteste cand se schimba starea documentului sau a e-Facturii.
  const flow = useList((isInvoice || isReceipt) && doc?.id ? `/api/documents/${doc.id}/flow/` : null, `${refs.version}:${doc?.status}:${doc?.efactura?.number ?? ""}:${doc?.efactura?.state ?? ""}:${doc?.incoming?.number ?? ""}`).rows;
  // Dupa inregistrare banda cu treptele tine locul randului de stare.
  const showFlow = Boolean(flow?.steps?.length) && doc?.status !== "draft";
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // Modificat de om si nesalvat: fereastra intreaba inainte sa se inchida. Ce completeaza programul singur nu conteaza.
  const touched = useRef(false);
  const base = useRef(null);
  const dirty = useRef(false);
  const [many, setMany] = useState(() => new Set());
  const [undo, setUndo] = useState(null);
  const undoTimer = useRef(null);
  const [find, setFind] = useState("");
  const findBox = useRef(null);
  const [hiddenCols, setHiddenCols] = useRemembered("docLines", "hidden", []);

  const titleRef = useRef(onTitle);
  titleRef.current = onTitle;

  const apply = useCallback((data) => {
    touched.current = false;
    setDoc(data);
    setForm({ company: data.company, partner: data.partner ?? "", contract: data.contract ?? "", warehouse: data.warehouse ?? "", to_warehouse: data.to_warehouse ?? "", money_account: data.money_account ?? "", to_money_account: data.to_money_account ?? "", category: data.category ?? "", date: data.date, due_date: data.due_date ?? "", note: data.note ?? "", total: data.total, seller: data.seller ?? "", currency: data.currency || "MDL", amount_currency: data.amount_currency ?? "", rate: data.rate ? String(Number(data.rate)) : "", rate_manual: Boolean(data.rate_manual), rate_type: data.rate_type ?? "", details: data.details ?? {} });
    if (!data.lines.length && data.doc_type !== "inventory") setLines([]);
    if (data.lines.length) setLines(data.lines.map((l) => ({
      id: l.id, role: l.role, product: l.product, qty: String(Number(l.qty)), price: String(Number(l.price)), vat_rate: String(Number(l.vat_rate)), book_qty: l.book_qty === null ? "" : String(Number(l.book_qty)), serials: l.serials.join("\n"), costs: costsFrom(l.serials, l.serial_costs),
      discount: Number(l.discount) ? plain(l.discount) : "", note: text(l.note), places: plain(l.places), warranty_months: plain(l.warranty_months), expiry_date: text(l.expiry_date), new_sale_price: plain(l.new_sale_price), account: text(l.account), list_price: plain(l.list_price),
    })).map((l) => (QUOTES.includes(data.doc_type) ? quoteLine(l) : l)));
    titleRef.current(`${type?.title ?? "Document"} ${data.number || "ciornă"}`);
  }, [type]);

  useEffect(() => {
    if (docId) request(`/api/documents/${docId}/`).then(apply).catch((e) => setError(e.message));
  }, [docId, apply]);
  useEffect(() => {
    if (!form.company && refs.companies[0]) setForm((f) => ({ ...f, company: f.company || refs.companies[0].id }));
  }, [refs.companies, form.company]);
  // Documentul nou porneste pe depozitul implicit (cel real marcat „propus in documentele noi”).
  useEffect(() => {
    if (docId || docType !== "proforma" || form.due_date || !form.date) return;
    setForm((f) => (f.due_date ? f : { ...f, due_date: plusDays(f.date, 3) }));
  }, [docId, docType, form.due_date, form.date]);
  useEffect(() => {
    if (docId || form.warehouse || !type?.uses_lines) return;
    const proposed = realWarehouses(refs.warehouses).find((w) => w.is_default);
    if (proposed) setForm((f) => (f.warehouse ? f : { ...f, warehouse: proposed.id }));
  }, [docId, form.warehouse, refs.warehouses, type]);

  // La depozit sau dupa scanare documentul nu se mai modifica: operatorul il aduce intai inapoi.
  const editable = !doc || (doc.status === "draft" && !doc.is_auto && !doc.flow);
  const inFlow = FLOW_TYPES.includes(docType);
  const state = JSON.stringify([form, lines]);
  useEffect(() => { if (!touched.current) base.current = state; });
  dirty.current = editable && touched.current && base.current !== null && base.current !== state;
  useEffect(() => (guardKey ? setGuard(guardKey, () => !dirty.current || confirmAction({
    title: "Închizi fără să salvezi?", message: "Modificările din document se pierd.", confirm: "Închide fără salvare", cancel: "Rămân în document", danger: true,
  })) : undefined), [guardKey]);
  useEffect(() => () => clearTimeout(undoTimer.current), []);
  // Fila ferestrei arata un punct cat timp sunt modificari nesalvate.
  const unsaved = dirty.current;
  useEffect(() => { if (guardKey) markDirty(guardKey, unsaved); }, [guardKey, unsaved]);
  useEffect(() => () => { if (guardKey) markDirty(guardKey, false); }, [guardKey]);
  const moneyAccount = refs.moneyAccounts.find((a) => String(a.id) === String(form.money_account));
  const currencies = accountCurrencies(moneyAccount);
  const set = (field) => (e) => setForm({ ...form, [field]: e.target.value });
  const productOf = (id) => refs.products.find((p) => String(p.id) === String(id));
  const partner = refs.partners.find((p) => String(p.id) === String(form.partner));
  // Contractul se alege dupa partener; cel principal e propus. Pe „Numerar” documentul nu pleaca in 1C.
  const contractRows = useList(hasPartner && form.partner ? `/api/contracts/?partner=${form.partner}` : null).rows;
  // La vanzare: cat datoreaza clientul si ce are intarziat, ca sa stii inainte de a-i vinde.
  const [summary, setSummary] = useState(null);
  const sells = ["invoice", "offer", "proforma", "reservation"].includes(docType);
  useEffect(() => {
    setSummary(null);
    if (!sells || !form.partner) return undefined;
    let live = true;
    request(`/api/partners/${form.partner}/summary/`).then((data) => { if (live) setSummary(data); }).catch(() => {});
    return () => { live = false; };
  }, [sells, form.partner]);
  const warning = clientWarning(summary, money);
  const contracts = useMemo(
    () => contractRows.filter((c) => String(c.partner) === String(form.partner) && (!c.closed || String(c.id) === String(form.contract))),
    [contractRows, form.partner, form.contract],
  );
  const contract = contracts.find((c) => String(c.id) === String(form.contract));
  useEffect(() => {
    if (!editable || form.contract || !contracts.length) return;
    const proposed = proposedContract(contracts);
    if (proposed) setForm((f) => (f.contract ? f : { ...f, contract: proposed.id }));
  }, [contracts, form.contract, editable]);
  const setLine = (index, patch) => setLines(lines.map((line, i) => (i === index ? { ...line, ...patch } : line)));
  const selling = SELLING.includes(docType);
  const sellers = useList(selling ? "/api/sellers/" : null).rows;
  const grid = useClientGrid(selling ? form.partner : null);
  // Pretul scris in valuta se trece in lei la cursul implicit (maib vinde) al zilei documentului.
  const priceCurrencies = useList(selling ? "/api/currencies/" : null).rows;
  const hasCurrency = IN_CURRENCY.includes(docType);
  const dayRates = useList((selling || hasCurrency) && form.date ? `/api/rates/?date=${form.date}` : null).rows;
  // Documentul in valuta tine un tip de curs (BNM, maib, Deghest, diler, scris de mana). Preturile sunt in valuta,
  // sumele in lei. Tipurile si cursurile zilei vin o data, pentru ziua documentului.
  const foreignDoc = hasCurrency && form.currency && form.currency !== "MDL";
  const foreignMoney = Boolean(type?.uses_money) && form.currency && form.currency !== "MDL";
  const rateTable = useRateDay(form.date, hasCurrency || Boolean(type?.uses_money) || selling);
  const rateType = form.rate_type || defaultRateType(rateTable, docType, form.partner, contract?.kind ?? "");
  const tableRate = foreignDoc || foreignMoney ? rateOf(rateTable, rateType, form.currency) : null;
  const docRate = foreignDoc || foreignMoney ? Number(rateType === MANUAL ? form.rate : tableRate) || 0 : 1;
  const setRate = (patch) => setForm((f) => ({ ...f, ...patch }));
  // Preturile scrise in valuta in nomenclator se trec in lei la tipul de curs ales pentru ele pe document.
  const priceType = form.details?.price_rate_type || defaultRateType(rateTable, "price");
  const priceRates = rateTable
    ? Object.fromEntries(["USD", "EUR"].map((code) => [code, rateOf(rateTable, priceType, code)]).filter(([, rate]) => rate))
    : dayRates?.rates;
  const [choosing, setChoosing] = useState(null);
  const foreign = selling ? [...new Set(lines.map((line) => priceCurrency(productOf(line.product), priceCurrencies)).filter(Boolean))] : [];
  const allProducts = useMemo(() => refs.products.map((p) => ({ value: p.id, label: `${p.code} ${p.name}`, disabled: p.disabled })), [refs.products]);
  const productOptions = (current) => allProducts.filter((o) => !o.disabled || String(o.value) === String(current));
  const pickProduct = (index, id) => {
    const product = productOf(id);
    const currency = selling && product ? priceCurrency(product, priceCurrencies) : "";
    const sold = selling && product ? leiPrice(gridPrice(product, grid), currency, priceRates) : null;
    if (sold?.missing) setError(`Nu este curs ${currency} pentru ziua documentului. Prețul produsului a rămas în ${currency}: scrie-l în lei.`);
    if (isRevaluation) {
      // Marfa fara serii porneste de la costul ei mediu de acum.
      setLine(index, { product: id, vat_rate: "0", serials: "", costs: {}, price: String(Number(costs?.[String(id)]?.avg_cost) || 0) });
      return;
    }
    setLine(index, { product: id, price: sold ? sold.price : lines[index].price, vat_rate: product ? product.vat_rate : "20", list_price: "" });
  };
  const amounts = useMemo(() => docTotals(lines, docRate || 1), [lines, docRate]);
  /* Oferta si contul: pretul de lista vine din piata (cel mai mic concurent minus regula, nu sub cost + adaosul minim).
     Randurile noi il primesc singure; „Recalculeaza din piata” il aduce din nou pe toate. */
  const [market, setMarket] = useState({});
  const [quoteRule, setQuoteRule] = useState(null);
  const [ruleOpen, setRuleOpen] = useState(false);
  /* Oferta: comutatoarele Stoc, Cost si 1C (ca in Produse), ce a primit clientul ultima data, coloanele proprii si sortarea. */
  const [quoteShow, setQuoteShow] = useRemembered("quoteLines", "show", { stock: false, cost: false, onec: false });
  const seesCost = canSee(refs.me, "products");
  const savedColumns = useColumns();
  const [quoteExtra, setQuoteExtra] = useState({});
  const [clientPrices, setClientPrices] = useState({});
  const [quoteSort, setQuoteSort] = useState({});
  const [watching, setWatching] = useState(null);
  const [colRates, setColRates] = useState(null);
  const quoteIds = isQuote ? [...new Set(lines.map((l) => l.product).filter(Boolean))].sort().join(",") : "";
  const ownAll = isQuote ? columnsFor(savedColumns, "quotes", { withCost: seesCost, rates: colRates ?? {} }) : [];
  const ownShown = ownAll.filter((column) => !column.when || quoteShow[column.when] || (column.when === "stock" && quoteShow.cost));
  const needsExtra = quoteShow.stock || (quoteShow.cost && seesCost) || quoteShow.onec || ownShown.length > 0;
  useEffect(() => {
    if (!quoteIds || !needsExtra) return;
    request(`/api/products/?stock=1${quoteShow.onec ? "&onec=1" : ""}&ids=${quoteIds}`)
      .then((rows) => setQuoteExtra(Object.fromEntries(rows.map((row) => [String(row.id), row]))))
      .catch(() => { /* fara stoc si cost coloanele raman goale */ });
  }, [quoteIds, needsExtra, quoteShow.onec]);
  useEffect(() => {
    if (!quoteIds || !form.partner) { setClientPrices({}); return; }
    request(`/api/competitors/quote/?products=${quoteIds}&partner=${form.partner}`).then((data) => setClientPrices(data.last ?? {})).catch(() => setClientPrices({}));
  }, [quoteIds, form.partner]);
  const hereName = refs.warehouses?.find((w) => String(w.id) === String(form.warehouse))?.name;
  const quoteRows = isQuote ? lines.map((line, index) => {
    const row = quoteRow(line, productOf(line.product), {
      sum: amounts.rows[index]?.gross, found: market[String(line.product)], extra: quoteExtra[String(line.product)], here: hereName,
      rate: foreignDoc ? docRate : 1,
    });
    for (const column of ownAll) row[column.key] = column.value(row);
    return row;
  }) : [];
  const quoteProfit = quoteRows.reduce((all, row) => (row.profit == null ? all : all + row.profit), 0);
  const sortQuote = (key) => {
    const dir = quoteSort.key === key && quoteSort.dir === "asc" ? "desc" : "asc";
    setQuoteSort({ key, dir });
    setLines(sortLines(lines, quoteRows, key, dir));
    setPicked(0);
    setMany(new Set());
  };
  const toggleQuote = (key) => setQuoteShow({ ...quoteShow, [key]: !quoteShow[key] });
  const wantsRates = ownShown.some((column) => column.usesRates);
  useEffect(() => {
    if (wantsRates && !colRates) request("/api/rates/").then((data) => setColRates(data.rates ?? {})).catch(() => setColRates({}));
  }, [wantsRates, colRates]);
  const loadMarket = async (ids) => {
    const data = await request(`/api/competitors/quote/?products=${ids.join(",")}`);
    setMarket((known) => ({ ...known, ...Object.fromEntries(ids.map((id) => [String(id), data.prices[String(id)] ?? null])) }));
    setQuoteRule(data.rule);
    return data.prices;
  };
  const unpriced = isQuote && editable ? [...new Set(lines.filter((l) => l.product && l.list_price === "").map((l) => l.product))].join(",") : "";
  useEffect(() => {
    if (!unpriced) return;
    loadMarket(unpriced.split(","))
      .then((prices) => setLines((now) => fillMarket(now, prices, foreignDoc ? docRate : 1)))
      .catch(() => setLines((now) => fillMarket(now, {})));
  }, [unpriced]);
  // Ciorna deschisa din nou: eticheta de sub pret spune de unde vine pretul.
  const unknownMarket = isQuote && editable ? [...new Set(lines.filter((l) => l.product && l.list_price !== "" && !(String(l.product) in market)).map((l) => l.product))].join(",") : "";
  useEffect(() => {
    if (unknownMarket) loadMarket(unknownMarket.split(",")).catch(() => { /* fara piata etichetele lipsesc */ });
  }, [unknownMarket]);
  const setDetail = (key, value) => setForm((f) => ({ ...f, details: { ...f.details, [key]: value } }));
  // Costul si ultima intrare a produselor se aduc doar cand sunt cerute: lista e mare.
  const [showCost, setShowCost] = useState(false);
  const [showLast, setShowLast] = useState(false);
  const [showAccounts, setShowAccounts] = useState(false);
  const [accounting, setAccounting] = useState(false);
  const setDetails = (patch) => setForm((f) => ({ ...f, details: { ...f.details, ...patch } }));
  const [costs, setCosts] = useState(null);
  const loadCosts = async () => {
    if (costs) return costs;
    const rows = await request("/api/products/?stock=1");
    const map = Object.fromEntries(rows.map((p) => [String(p.id), { avg_cost: p.avg_cost, last_in_price: p.last_in_price, places: p.stock_by_warehouse ?? [] }]));
    setCosts(map);
    return map;
  };
  // Transferul arata, pe fiecare rand, cat este in depozitul din care pleaca marfa.
  useEffect(() => {
    if (isTransfer) loadCosts().catch(() => { /* fara stoc, transferul se scrie la fel */ });
  }, [isTransfer]);
  // Reevaluarea arata costul de acum: al fiecarei serii (din registru) si costul mediu al marfii fara serii.
  const [nowCosts, setNowCosts] = useState({});
  useEffect(() => {
    if (isRevaluation) loadCosts().catch(() => { /* fara drept la costuri coloana „Acum” ramane goala */ });
  }, [isRevaluation]);
  const unknownSerials = isRevaluation ? lines.flatMap((l) => parseSerials(l.serials ?? "")).filter((n) => !(n in nowCosts)).join(",") : "";
  useEffect(() => {
    if (!unknownSerials) return undefined;
    const numbers = unknownSerials.split(",");
    const timer = setTimeout(() => {
      request("/api/serials/costs/", { method: "POST", body: { numbers } })
        .then((found) => setNowCosts((map) => ({ ...map, ...Object.fromEntries(numbers.map((n) => [n, found[n]?.cost ?? null])) })))
        .catch(() => { /* costul de acum ramane necunoscut */ });
    }, 300);
    return () => clearTimeout(timer);
  }, [unknownSerials]);
  const nowCost = (l) => {
    if (!productOf(l.product)?.tracks_serials) return costs?.[String(l.product)]?.avg_cost ?? null;
    const known = parseSerials(l.serials ?? "").map((n) => nowCosts[n]).filter((value) => value != null);
    return known.length ? known.reduce((sum, value) => sum + Number(value), 0) / known.length : null;
  };
  // La reevaluare, seria fara cost nou ramane la costul de acum.
  const withCurrent = (l) => {
    const next = { ...l.costs };
    for (const n of parseSerials(l.serials ?? "")) if (!String(next[n] ?? "").trim() && nowCosts[n] != null) next[n] = String(Number(nowCosts[n]));
    return { ...l, costs: next, price: averagePrice(l.serials, next, l.price) };
  };
  const sourceName = isTransfer ? refs.warehouses?.find((w) => String(w.id) === String(form.warehouse))?.name : "";
  const inSource = (id) => {
    if (!costs || !id) return null;
    return Number((costs[String(id)]?.places ?? []).find((place) => place.warehouse === sourceName)?.qty ?? 0);
  };
  const withCost = (id, map = costs) => { const product = productOf(id); return product ? { ...product, ...(map?.[String(id)] ?? {}) } : undefined; };
  const [menu, setMenu] = useState(null);
  const [ask, setAsk] = useState(null);
  // Randurile sterse se pot aduce inapoi cateva secunde.
  const dropLines = (chosen, label) => {
    clearTimeout(undoTimer.current);
    setUndo({ lines, label });
    undoTimer.current = setTimeout(() => setUndo(null), 7000);
    setLines(removeLines(lines, chosen));
    setMany(new Set());
    setPicked(Math.max(0, Math.min(Math.min(...chosen), lines.length - chosen.size - 1)));
  };
  const removeLine = (index) => dropLines(new Set([index]), "Rândul a fost șters.");
  const bringBack = () => { clearTimeout(undoTimer.current); setLines(undo.lines); setUndo(null); };
  const clickLine = (event, index) => {
    setMany(pickLines(many, picked, index, { ctrl: event.ctrlKey || event.metaKey, shift: event.shiftKey }));
    if (!event.shiftKey) setPicked(index);
  };
  /* Pretul cu care intra un produs pe rand: la vanzare cel din grila clientului, in lei; la intrare, ultima intrare. */
  const sellPrice = (product) => {
    const sold = leiPrice(gridPrice(product, grid), priceCurrency(product, priceCurrencies), priceRates);
    if (!sold || sold.missing) return "0";
    // Factura in valuta: pretul din lista (in lei) se trece in valuta documentului, la cursul lui.
    return foreignDoc && docRate ? String(Math.round((Number(sold.price) / docRate) * 100) / 100) : String(sold.price);
  };
  const addProducts = (items) => {
    // La intrare randul porneste cu contul de la ultima intrare a produsului, daca a avut unul aparte.
    // Pe oferta pretul din cos (din piata sau scris de mana) ramane pretul de lista al randului.
    const made = items.map((item) => ({ ...BLANK_LINE, product: item.product, qty: item.qty, price: item.price, vat_rate: productOf(item.product)?.vat_rate ?? "20", account: isReceipt ? item.account ?? "" : "", ...(isQuote && Number(item.price) ? { list_price: item.price } : {}) }));
    if (choosing?.index != null && made[0]) setLine(choosing.index, { product: made[0].product, price: made[0].price, vat_rate: made[0].vat_rate, serials: "", list_price: "" });
    else { setLines([...lines, ...made]); setPicked(lines.length); }
    setChoosing(null);
    setTab("lines");
  };

  // Tipul de curs pleaca la server; cursul doar cand e scris de mana, altfel il pune serverul din ziua documentului.
  const rateBody = (foreign) => (foreign
    ? { rate_type: rateType, rate_manual: rateType === MANUAL, ...(rateType === MANUAL ? { rate: form.rate || "0" } : {}) }
    : { rate_type: "", rate_manual: false });
  const save = async () => {
    const body = { company: form.company, doc_type: docType, date: form.date, partner: form.partner || null, contract: hasPartner ? form.contract || null : null, due_date: form.due_date || null, note: form.note, ...(selling && form.seller ? { seller: form.seller } : {}) };
    if (type.uses_lines) {
      body.warehouse = form.warehouse || null;
      body.to_warehouse = form.to_warehouse || null;
      body.lines = lines.map((l) => lineBody(isRevaluation ? withCurrent(l) : l));
      body.details = form.details ?? {};
      if (hasCurrency) Object.assign(body, { currency: form.currency || "MDL", ...rateBody(foreignDoc) });
      if (isInventory) body.category = form.category || null;
    } else {
      const foreign = form.currency && form.currency !== "MDL";
      Object.assign(body, {
        currency: form.currency || "MDL",
        ...rateBody(foreign),
        amount_currency: foreign ? form.amount_currency || "0" : null,
        total: foreign ? "0" : form.total,
        money_account: form.money_account || null,
        to_money_account: form.to_money_account || null,
        category: form.category || null,
      });
    }
    const saved = await request(doc ? `/api/documents/${doc.id}/` : "/api/documents/", { method: doc ? "PUT" : "POST", body });
    apply(saved);
    refs.bump();
    return saved;
  };
  const guarded = (work) => async () => {
    setError("");
    setNotice("");
    try {
      await work();
    } catch (e) {
      setError(e.message);
    }
  };
  const recalcMarket = guarded(async () => {
    const prices = await loadMarket([...new Set(lines.filter((l) => l.product).map((l) => l.product))]);
    const { lines: next, changed } = refreshMarket(lines, prices, foreignDoc ? docRate : 1);
    setLines(next);
    setNotice(changed ? `Prețul din piață a fost pus pe ${changed} ${changed === 1 ? "rând" : "rânduri"}; reducerile au rămas.` : "Prețurile sunt deja cele din piață.");
  });
  const [attachment, setAttachment] = useState(null);
  const pickAttachment = (event) => {
    const file = event.target.files[0];
    if (!file) {
      setAttachment(null);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => setAttachment({ name: file.name, content: String(reader.result).split(",")[1] });
    reader.readAsDataURL(file);
  };
  const WARN = {
    unpost: { title: "Anulezi înregistrarea?", message: "Documentul redevine ciornă: mișcările de stoc și de bani se scot până la o nouă înregistrare.", confirm: "Anulează înregistrarea", danger: true },
    unpay: { title: "Anulezi plata?", message: "Încasările create automat pentru această factură se șterg, iar factura redevine neplătită.", confirm: "Anulează plata", danger: true },
    "efactura-send": { title: "Trimiți factura la e-Factura?", message: "Factura pleacă la SFS și ajunge la client. După semnare nu se mai poate modifica, doar anula prin SFS.", confirm: "Trimite la SFS" },
    "from-warehouse": { title: "Aduci documentul înapoi?", message: "Documentul iese din lista depozitarului. După modificări îl trimiți din nou.", confirm: "Adu înapoi" },
    "fill-inventory": { title: "Completezi din stoc?", message: "Rândurile de acum se înlocuiesc cu stocul din depozit.", confirm: "Completează" },
  };
  const run = (action, body) => guarded(async () => {
    const warn = WARN[action];
    if (warn && (action !== "fill-inventory" || lines.some((l) => l.product)) && !(await confirmAction(warn))) return;
    const current = editable ? await save() : doc;
    apply(await request(`/api/documents/${current.id}/${action}/`, { method: "POST", body }));
    refs.bump();
  });
  const addCounted = (productId, serial) => {
    const index = lines.findIndex((l) => String(l.product) === String(productId));
    if (index < 0) {
      setLines([...lines, { product: productId, qty: "1", price: "0", vat_rate: "0", book_qty: "0", serials: serial ?? "" }]);
      setPicked(lines.length);
      return;
    }
    const current = lines[index];
    setPicked(index);
    if (serial) {
      const numbers = parseSerials(current.serials);
      if (numbers.includes(serial)) {
        setNotice(`Seria ${serial} este deja numărată.`);
        return;
      }
      setLine(index, { serials: [...numbers, serial].join("\n"), qty: String(numbers.length + 1) });
    } else {
      setLine(index, { qty: String(Number(current.qty) + 1) });
    }
  };
  /* La reevaluare seria scanata vine cu produsul si costul ei de acum, care e si costul nou pana il schimbi. */
  const addRevalued = (productId, serial, cost) => {
    const now = String(Number(cost) || 0);
    setNowCosts((map) => ({ ...map, [serial]: cost }));
    const index = lines.findIndex((l) => String(l.product) === String(productId));
    if (index < 0) {
      setLines([...lines, { ...BLANK_LINE, product: productId, qty: "1", vat_rate: "0", price: now, serials: serial, costs: { [serial]: now } }]);
      setPicked(lines.length);
      return;
    }
    const current = lines[index];
    setPicked(index);
    const numbers = parseSerials(current.serials ?? "");
    if (numbers.includes(serial)) { setNotice(`Seria ${serial} este deja în listă.`); return; }
    const next = { serials: [...numbers, serial].join("\n"), costs: { ...current.costs, [serial]: now } };
    setLine(index, { ...next, qty: String(numbers.length + 1), price: averagePrice(next.serials, next.costs, current.price) });
  };
  const scan = guarded(async () => {
    const code = scanText.trim();
    setScanText("");
    if (!code) return;
    const product = refs.products.find((p) => p.barcode === code || p.code === code);
    if (isRevaluation) {
      if (product && !product.tracks_serials) {
        const index = lines.findIndex((l) => String(l.product) === String(product.id));
        if (index >= 0) { setPicked(index); setLine(index, { qty: String(Number(lines[index].qty) + 1) }); return; }
        const avg = (costs ?? await loadCosts().catch(() => ({})))?.[String(product.id)]?.avg_cost;
        setLines([...lines, { ...BLANK_LINE, product: product.id, qty: "1", vat_rate: "0", price: String(Number(avg) || 0) }]);
        setPicked(lines.length);
        return;
      }
      const found = (await request("/api/serials/costs/", { method: "POST", body: { numbers: [code] } }))[code.replace(/\s+/g, "").toUpperCase()];
      if (!found) throw new Error(`Seria ${code} nu este în evidență.`);
      addRevalued(found.product, code.replace(/\s+/g, "").toUpperCase(), found.cost);
      return;
    }
    if (product && !product.tracks_serials) {
      addCounted(product.id);
      return;
    }
    const found = (await request(`/api/serials/?q=${encodeURIComponent(code)}`)).find((row) => row.number === code);
    if (found) {
      addCounted(found.product, code);
      return;
    }
    if (productOf(lines[picked]?.product)?.tracks_serials) {
      addCounted(lines[picked].product, code);
      return;
    }
    throw new Error(`Codul ${code} nu a fost găsit.`);
  });
  const startPaying = () => {
    const main = refs.moneyAccounts.find((a) => a.is_default) ?? refs.moneyAccounts[0];
    setPaying([{ account: main?.id ?? "", amount: doc.total }, { account: "", amount: "" }]);
  };
  const setPart = (index, patch) => setPaying(paying.map((part, i) => (i === index ? { ...part, ...patch } : part)));
  const confirmPay = guarded(async () => {
    const parts = paying.filter((part) => part.account && Number(part.amount) > 0);
    if (!(await confirmAction({
      title: "Marchezi factura plătită?", message: `Se creează ${parts.length === 1 ? "încasarea" : `${parts.length} încasări`} pentru ${money(doc.total)} lei.`, confirm: "Marchează plătită",
    }))) return;
    apply(await request(`/api/documents/${doc.id}/pay/`, { method: "POST", body: { parts } }));
    setPaying(null);
    refs.bump();
  });
  const ok = guarded(async () => {
    if (editable) await save();
    onClose(true);
  });
  const saveNow = guarded(async () => { await save(); setNotice("Ciorna a fost salvată."); });
  /* Oferta si contul se tiparesc inregistrate (cu numar, fara „Ciornă”); celelalte documente se tiparesc cum sunt. */
  const readyQuote = async () => {
    let current = editable ? await save() : doc;
    if (isQuote && current.status === "draft") {
      current = await request(`/api/documents/${current.id}/post/`, { method: "POST" });
      apply(current);
      refs.bump();
    }
    return current;
  };
  const print = guarded(async () => {
    const current = await readyQuote();
    await refs.openPrint(current.id, `Print ${current.number || "ciornă"}`);
  });
  const preview = guarded(async () => {
    const current = await readyQuote();
    refs.openPreview(current.id, `Print ${current.number || "ciornă"}`);
  });
  const canPost = editable || doc?.flow === "scanned";
  const copyDoc = guarded(async () => {
    const copy = await request(`/api/documents/${doc.id}/copy/`, { method: "POST" });
    refs.bump();
    refs.openDocument(copy.doc_type, copy.id);
  });
  const saveTemplate = (name) => guarded(async () => {
    const current = editable ? await save() : doc;
    await request(`/api/documents/${current.id}/template/`, { method: "POST", body: { name } });
    refs.bump();
    setNotice(`Șablonul „${name.trim()}” a fost salvat. Îl găsești în meniul Documente, la „Din șablon”.`);
  })();
  const derive = (code) => guarded(async () => {
    // Factura din oferta: intai se vede daca marfa e in depozit, ca sa nu ramana o factura care nu se poate inregistra.
    if (isQuote && code === "invoice" && quoteIds) {
      const stock = await request(`/api/products/?stock=1&ids=${quoteIds}`);
      const missing = missingStock(lines, stock, hereName);
      if (missing.length && !(await confirmAction({
        title: "Nu e destulă marfă în depozit",
        message: `${missing.slice(0, 6).map((item) => `${item.name}: trebuie ${item.need}, sunt ${item.have}`).join("; ")}${missing.length > 6 ? "; …" : ""}. Factura se poate face, dar nu se poate înregistra până nu intră marfa.`,
        confirm: "Creează factura oricum", cancel: "Înapoi la ofertă",
      }))) return;
    }
    const current = isQuote ? await readyQuote() : doc;
    const created = await request(`/api/documents/${current.id}/derive/`, { method: "POST", body: { doc_type: code } });
    refs.bump();
    refs.openDocument(code, created.id);
  });

  const addLine = () => { if (isTrade) setChoosing({ kind: "products" }); else { setLines([...lines, newLine()]); setPicked(lines.length); setTab("lines"); } };
  const toggleCost = guarded(async () => {
    if (showCost) { setShowCost(false); return; }
    const map = await loadCosts();
    if (!Object.values(map).some((c) => c.avg_cost != null || c.last_in_price != null)) throw new Error("Nu ai drept să vezi costurile sau încă nu există intrări.");
    setShowCost(true);
  });
  const toggleLast = guarded(async () => {
    if (!showLast) await loadCosts();
    setShowLast(!showLast);
  });
  /* Pretul = costul cunoscut (mediu din stoc sau ultima intrare), plus un procent sau o suma; pe toate randurile. */
  const priceByCost = (options) => guarded(async () => {
    const map = await loadCosts();
    let missing = 0;
    setLines(lines.map((l) => {
      const price = priceFromCost(unitCost(withCost(l.product, map)), options);
      if (price === null) { if (l.product) missing += 1; return l; }
      return { ...l, price };
    }));
    setShowCost(true);
    if (missing) setNotice(`${missing} ${missing === 1 ? "rând a rămas neschimbat: produsul nu are cost" : "rânduri au rămas neschimbate: produsele nu au cost"}.`);
  })();
  const lastPrices = guarded(async () => {
    const map = await loadCosts();
    setLines(lines.map((l) => (map[String(l.product)]?.last_in_price != null ? { ...l, price: String(Number(map[String(l.product)].last_in_price)) } : l)));
  });
  const applyDiscount = (value, only) => {
    // Pe oferta si pe cont reducerea coboara pretul special; pretul de lista ramane.
    setLines(lines.map((l, index) => (!only || only.has(index) ? (isQuote ? { ...l, pct: value, price: specialFrom(l.list_price, value) } : { ...l, discount: value }) : l)));
    const where = only ? `${only.size} rânduri` : "toate rândurile";
    setNotice(Number(value) ? `Reducerea de ${Number(value)}% a fost pusă pe ${where}.` : `Reducerea a fost scoasă de pe ${where}.`);
  };
  // Randuri lipite din Excel: cod (sau cod de bare), cantitate, pret. Fara pret se ia cel din lista.
  const pasteRows = (pasted) => {
    const { found, missing } = matchPasted(parsePasted(pasted), refs.products);
    if (found.length) {
      setLines([...lines, ...found.map((item) => ({
        ...BLANK_LINE, product: item.product, qty: item.qty, vat_rate: productOf(item.product)?.vat_rate ?? "20",
        price: item.price || (selling ? sellPrice(productOf(item.product)) : "0"), ...(isQuote && item.price ? { list_price: item.price } : {}),
      }))]);
      setPicked(lines.length);
    }
    setError(missing.length ? `Coduri negăsite în nomenclator: ${missing.slice(0, 10).join(", ")}${missing.length > 10 ? "…" : ""}.` : "");
    setNotice(found.length ? `${found.length} ${found.length === 1 ? "rând adăugat" : "rânduri adăugate"}.` : "");
  };
  const submitAsk = (event) => {
    event.preventDefault();
    const { kind, value } = ask;
    setAsk(null);
    if (kind === "discount") applyDiscount(value);
    else if (kind === "discount-many") applyDiscount(value, many);
    else if (kind === "template") saveTemplate(value);
    else if (kind === "paste") pasteRows(value);
    else priceByCost(kind === "percent" ? { percent: value } : { plus: value });
  };
  const jump = () => {
    const at = findLine(lines, productOf, find, picked);
    if (at < 0) { setNotice(`„${find}” nu este în rândurile documentului.`); return; }
    setNotice("");
    setPicked(at);
    setMany(new Set([at]));
    requestAnimationFrame(() => sectionRef.current?.querySelector(`tr[data-line="${at}"]`)?.scrollIntoView({ block: "nearest" }));
  };
  const columnMenu = (event) => {
    event.preventDefault();
    const toggle = (key) => setHiddenCols(hiddenCols.includes(key) ? hiddenCols.filter((item) => item !== key) : [...hiddenCols, key]);
    setMenu({ x: event.clientX, y: event.clientY, items: [
      ...OPTIONAL_COLUMNS.filter(([key]) => !(isReceipt && (key === "discount" || key === "note")) && !(isQuote && QUOTE_HIDDEN.includes(key))).map(([key, label]) => ({ label, checked: !hiddenCols.includes(key), onSelect: () => toggle(key) })),
      ...(hiddenCols.length ? ["-", { label: "Arată toate coloanele", onSelect: () => setHiddenCols([]) }] : []),
    ] });
  };
  const move = (index, step) => { if (index + step < 0 || index + step >= lines.length) return; setLines(moveLine(lines, index, step)); setPicked(index + step); };
  /* Meniul de clic dreapta al randurilor, ca in TN. index = null: clic pe locul gol al tabelului. */
  const rowMenu = (event, index) => {
    event.preventDefault();
    const onRow = index != null && index < lines.length;
    // Mai multe randuri alese: raman doar actiunile in bloc.
    if (onRow && editable && many.size > 1 && many.has(index)) {
      setMenu({ x: event.clientX, y: event.clientY, items: [
        { label: `Șterge ${many.size} rânduri`, danger: true, onSelect: () => dropLines(many, `${many.size} rânduri au fost șterse.`) },
        ...(!isReceipt ? [{ label: `Reducere pe ${many.size} rânduri…`, onSelect: () => setAsk({ kind: "discount-many", value: "" }) }] : []),
      ] });
      return;
    }
    if (onRow) { setPicked(index); setMany(new Set([index])); }
    const product = onRow ? productOf(lines[index].product) : null;
    const lots = onRow ? margins?.[String(lines[index].id)]?.lots ?? [] : [];
    const items = [
      ...(editable ? [
        { label: "Adaugă produse", keys: "Ins", onSelect: addLine },
        ...(onRow ? [
          { label: "Schimbă produsul", keys: "F2", onSelect: () => setChoosing({ kind: "products", index }) },
          { label: "Șterge rândul", keys: "Ctrl+Del", danger: true, onSelect: () => removeLine(index) },
          { label: "Mută mai sus", keys: "Ctrl+↑", disabled: index === 0, onSelect: () => move(index, -1) },
          { label: "Mută mai jos", keys: "Ctrl+↓", disabled: index === lines.length - 1, onSelect: () => move(index, 1) },
        ] : []),
        { label: "Lipește rânduri din Excel…", onSelect: () => setAsk({ kind: "paste", value: "" }) },
        ...(lines.length ? [{ label: "Golește tabelul", danger: true, onSelect: () => dropLines(new Set(lines.map((_, i) => i)), "Tabelul a fost golit.") }] : []),
        "-",
      ] : []),
      ...(onRow ? [{ label: "Fișa produsului: mișcare și stoc", keys: "F6", disabled: !product, onSelect: () => refs.actions.productCard(product) }] : []),
      { label: "Stare depozit", onSelect: () => refs.actions.stock() },
      ...lots.map((lot) => ({ label: `Deschide intrarea ${lot.number}`, onSelect: () => refs.openDocument("receipt", lot.id) })),
      ...(isQuote && editable && lines.length ? ["-", { label: "Recalculează prețurile din piață", onSelect: recalcMarket }] : []),
      ...(selling && !isQuote && !margins ? ["-", { label: "Arată costul și profitul", keys: "Alt+F12", checked: showCost, onSelect: toggleCost }] : []),
      ...(selling && !isQuote && editable && lines.length ? [
        { label: "Preț = cost, pe toate rândurile", onSelect: () => priceByCost({}) },
        { label: "Preț = cost + profit în %…", onSelect: () => setAsk({ kind: "percent", value: "" }) },
        { label: "Preț = cost + sumă în lei…", onSelect: () => setAsk({ kind: "plus", value: "" }) },
      ] : []),
      ...(!isReceipt && editable && lines.length ? [{ label: "Reducere pe tot documentul…", onSelect: () => setAsk({ kind: "discount", value: "" }) }] : []),
      ...(isReceipt && editable && lines.length ? ["-", { label: "Pune ultimul preț de intrare, pe toate rândurile", onSelect: lastPrices }] : []),
    ];
    setMenu({ x: event.clientX, y: event.clientY, items });
  };
  const onKeys = (event) => {
    const mod = event.ctrlKey || event.metaKey;
    const letter = String(event.key).toLowerCase();
    if (mod && letter === "s") { event.preventDefault(); if (editable) saveNow(); return; }
    if (mod && event.key === "Enter") { event.preventDefault(); if (canPost) run("post")(); return; }
    if (mod && letter === "p") { event.preventDefault(); if (doc || isQuote) print(); return; }
    if (mod && letter === "f" && type?.uses_lines) { event.preventDefault(); setTab("lines"); requestAnimationFrame(() => findBox.current?.focus()); return; }
    if (event.key === "Escape" && !choosing && !ask && !paying && !menu && !document.querySelector(".dialog, .context-menu")
      && !event.target.closest?.("input, textarea, select")) { event.preventDefault(); onClose(); return; }
    if (!isTrade || tab !== "lines" || choosing) return;
    if (event.key === "Insert" && editable) { event.preventDefault(); addLine(); }
    else if (event.key === "Delete" && event.ctrlKey && editable && lines.length > 0) { event.preventDefault(); removeLine(picked); }
    else if (event.key === "F12" && event.altKey && selling && !margins) { event.preventDefault(); toggleCost(); }
    else if (event.key === "F2" && editable && lines[picked] && event.target.tagName !== "INPUT") { event.preventDefault(); setChoosing({ kind: "products", index: picked }); }
    else if ((event.key === "ArrowUp" || event.key === "ArrowDown") && event.ctrlKey && editable) { event.preventDefault(); move(picked, event.key === "ArrowUp" ? -1 : 1); }
    else if (event.key === "F6" && productOf(lines[picked]?.product)) { event.preventDefault(); refs.actions.productCard(productOf(lines[picked].product)); }
  };
  // Seriile randului ales se verifica si pe server: care au mai fost in evidenta si ce forma au avut pana acum.
  const [known, setKnown] = useState(null);
  const chosenLine = lines[picked];
  const chosenTracks = Boolean(type?.uses_lines && productOf(chosenLine?.product)?.tracks_serials);
  const serialProduct = chosenTracks ? chosenLine.product : null;
  const serialText = chosenTracks ? chosenLine.serials ?? "" : "";
  const docKey = doc?.id ?? null;
  useEffect(() => {
    const numbers = parseSerials(serialText);
    if (!isReceipt || !editable || !serialProduct || !numbers.length) { setKnown(null); return undefined; }
    const timer = setTimeout(() => {
      request("/api/serials/check/", { method: "POST", body: { product: serialProduct, numbers, document: docKey } }).then(setKnown).catch(() => setKnown(null));
    }, 450);
    return () => clearTimeout(timer);
  }, [isReceipt, editable, serialProduct, serialText, docKey]);

  // Tastele merg si cand focusul nu e pe niciun camp (de exemplu dupa inchiderea unui meniu), cat timp fereastra e cea vizibila.
  const sectionRef = useRef(null);
  const keysRef = useRef(onKeys);
  keysRef.current = onKeys;
  useEffect(() => {
    const listen = (event) => {
      if (event.target !== document.body || !sectionRef.current?.offsetParent || document.querySelector(".dialog, .context-menu")) return;
      keysRef.current(event);
    };
    document.addEventListener("keydown", listen);
    return () => document.removeEventListener("keydown", listen);
  }, []);

  // Panoul de serii se largeste tragand de marginea lui stanga; dublu clic il readuce la latimea obisnuita.
  const [serialWidth, setSerialWidth] = useState(() => { try { return Number(localStorage.getItem("dm-serial-width")) || 190; } catch { return 190; } });
  const dragSerials = (event) => {
    event.preventDefault();
    const [startX, start] = [event.clientX, serialWidth];
    const total = sectionRef.current?.clientWidth ?? window.innerWidth;
    let last = start;
    const onMove = (e) => { last = panelWidth(start, startX - e.clientX, total); setSerialWidth(last); };
    const onUp = () => {
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerup", onUp);
      try { localStorage.setItem("dm-serial-width", String(last)); } catch { /* fara stocare latimea tine doar cat e deschisa fereastra */ }
    };
    document.addEventListener("pointermove", onMove);
    document.addEventListener("pointerup", onUp);
  };
  const resetSerials = () => { setSerialWidth(190); try { localStorage.removeItem("dm-serial-width"); } catch { /* nimic de sters */ } };

  if (!type) return null;
  const line = lines[picked];
  // Oferta si contul nu au serii: seriile se scriu pe factura, cand marfa chiar pleaca.
  const showSerials = type.uses_lines && !isQuote && productOf(line?.product)?.tracks_serials;
  const tracks = (l) => Boolean(productOf(l.product)?.tracks_serials);
  /* Costul pe fiecare serie: la intrare cand e pornit pe rand (sau are deja costuri), la reevaluare mereu. */
  const costPanel = Boolean(showSerials) && (isRevaluation || (isReceipt && (line.costMode || hasCosts(line.serials, line.costs))));
  const toggleSerialCosts = () => setLine(picked, costPanel
    ? { costMode: false, costs: {} }
    : { costMode: true, costs: prefill(line.serials, line.costs ?? {}, line.price) });
  const changeCosts = (patch) => {
    const next = { ...line, ...patch };
    const count = parseSerials(next.serials ?? "").length;
    setLine(picked, { ...patch, price: averagePrice(next.serials, next.costs, line.price), ...(isRevaluation ? { qty: String(count) } : {}) });
  };
  const serialCheck = showSerials ? checkSerials({
    text: line.serials ?? "", qty: line.qty, product: productOf(line.product), known: isReceipt && editable ? known : null,
    others: lines.flatMap((other, index) => (index === picked ? [] : parseSerials(other.serials ?? ""))),
  }) : null;
  const seesOnec = (isReceipt || isInvoice) && canSee(refs.me, "sync1c");
  const buying = isReceipt || docType === "vendor_return";
  // Descrierea umple ce ramane din randul ei, dupa campurile fiecarui tip de document.
  const noteSpan = isQuote ? "full" : isInvoice ? (foreignDoc ? "span-2" : "after-due") : isReceipt ? (foreignDoc ? "full" : "span-2")
    : selling ? (foreignDoc ? "span-3" : "span-5") : foreignDoc ? "after-due" : "wide";
  const supplierGap = isReceipt ? originalGap(form.details, amounts.gross, amounts.vat) : "";
  const accountsOn = showAccounts || lines.some((l) => l.account);
  // La oferta si la cont pasul urmator (cont de plata, factura) e buton, nu sta ascuns sub „Mai multe”.
  const nextSteps = isQuote && !doc?.is_auto ? (type?.derives ?? []).filter((item) => item.code === "proforma" || item.code === "invoice") : [];
  // Actiunile rare stau sub „Mai multe” si la clic dreapta pe antet; cele de zi cu zi raman butoane.
  const moreItems = [
    (doc || isQuote) && { label: "Previzualizare înainte de tipar", onSelect: preview },
    doc && docType === "invoice" && doc.status !== "draft" && { label: "Certificat de garanție", onSelect: guarded(() => refs.openPrint(doc.id, `Garanție ${doc.number}`, "warranty")) },
    doc?.status === "draft" && doc.flow && !doc.is_auto && { label: "Adu înapoi de la depozit", onSelect: run("from-warehouse") },
    // Bifa de mana are rost doar cat trimiterea automata in 1C nu e pornita pe server.
    doc?.stage?.code === "posted" && doc.stage.waiting.includes("1C") && !flow?.auto && { label: "Introdus în 1C", onSelect: run("in-1c", { value: true }) },
    doc?.status === "posted" && !doc.paid && !doc.is_auto && { label: "Anulează înregistrarea", onSelect: run("unpost") },
    doc?.paid && { label: "Anulează plata", onSelect: run("unpay") },
    ...(doc && doc.status !== "draft" ? type.derives.filter((item) => !nextSteps.includes(item)).map((item) => ({ label: `Creează: ${item.title}`, onSelect: derive(item.code) })) : []),
    doc && !doc.is_auto && !type.needs_source && { label: "Copiază ca nou", onSelect: copyDoc },
    doc && !doc.is_auto && !type.needs_source && type.uses_lines && { label: "Salvează ca șablon…", onSelect: () => setAsk({ kind: "template", value: "" }) },
    doc && { label: "Istoric și documente legate", onSelect: () => setTab("history") },
    doc?.number && { label: "Copiază numărul", onSelect: () => copyText(doc.number) },
    isQuote && editable && lines.length > 0 && { label: "Recalculează prețurile din piață", onSelect: recalcMarket },
    isQuote && canSee(refs.me, "products") && { label: "Regula prețului din piață…", onSelect: () => setRuleOpen(true) },
  ].filter(Boolean);
  const headMenu = (event) => {
    if (event.target.closest("input, textarea, select")) return;
    const first = [
      editable && { label: "Salvează", keys: "Ctrl+S", onSelect: saveNow },
      canPost && { label: "Înregistrează", keys: "Ctrl+Enter", onSelect: run("post") },
      doc && { label: "Tipărește", keys: "Ctrl+P", onSelect: print },
    ].filter(Boolean);
    if (!first.length && !moreItems.length) return;
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY, items: [...first, ...(first.length && moreItems.length ? ["-"] : []), ...moreItems] });
  };
  return (
    <section
      className="document" ref={sectionRef} onKeyDown={onKeys}
      onChangeCapture={() => { touched.current = true; }} onClickCapture={() => { touched.current = true; }}
    >
      <header className="doc-head" onContextMenu={headMenu}>
        <div className="doc-main">
          <div className="doc-title">
            <h2>{type.title}</h2>
            <span className="doc-number">{doc?.number || "fără număr"}</span>
          </div>
          <Stamp doc={doc} />
          {showFlow && <InvoiceFlow flow={flow} label={isInvoice ? "Drumul facturii" : "Drumul intrării"} />}
          {/* Starea scrisa sub titlu doar cand spune altceva decat stampila (la depozit, scanat): nu de doua ori „Înregistrat”. */}
          {!showFlow && doc?.stage && (doc.flow || doc.status !== "draft") && doc.stage.label !== (doc.paid ? "Plătit" : STATUS[doc.status]) && (
            <p className="stage-line"><span className={`doc-stage s-${doc.stage.code}`}>{doc.stage.label}</span>{doc.stage.waiting && <span className="muted">{doc.stage.waiting}</span>}</p>
          )}
          <div className="grid">
            <label>Data<DateInput value={form.date} onChange={set("date")} disabled={!editable} /></label>
            {refs.companies.length > 1 && (
              <label>Firmă
                <select value={form.company} onChange={set("company")} disabled={!editable}>
                  {refs.companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </label>
            )}
            {type.uses_money && (
              <label>{isMoneyMove ? "Din contul" : "Cont sau casă"}
                <select value={form.money_account} onChange={(e) => {
                  const account = refs.moneyAccounts.find((a) => String(a.id) === e.target.value);
                  const currencies = accountCurrencies(account);
                  setForm({ ...form, money_account: e.target.value, currency: currencies.includes(form.currency) ? form.currency : currencies[0] });
                }} disabled={!editable}>
                  <option value="">Alege</option>
                  {refs.moneyAccounts.map((a) => <option key={a.id} value={a.id}>{a.name}{accountCurrencies(a).join("") !== "MDL" ? ` (${accountCurrencies(a).join(", ")})` : ""}</option>)}
                </select>
              </label>
            )}
            {isMoneyMove && (
              <label>În contul
                <select value={form.to_money_account} onChange={set("to_money_account")} disabled={!editable}>
                  <option value="">Alege</option>
                  {refs.moneyAccounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                </select>
              </label>
            )}
            {isInventory && (
              <label>Articol de cheltuială
                <select value={form.category} onChange={set("category")} disabled={!editable}>
                  <option value="">Alege</option>
                  {refs.categories.filter((c) => c.kind === "expense").map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </label>
            )}
            {(docType === "cash_in" || docType === "cash_out") && (
              <label>Articol
                <select value={form.category} onChange={set("category")} disabled={!editable}>
                  <option value="">Fără articol</option>
                  {refs.categories.filter((c) => c.kind === (docType === "cash_in" ? "income" : "expense")).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </label>
            )}
            {hasPartner && (
              <label>{type.uses_money ? "Partener" : docType === "receipt" || docType === "vendor_return" ? "Furnizor" : "Client"}
                <button
                  type="button" className="bank-field" aria-haspopup="dialog" aria-label="Partener" title={partner?.name ? `${partner.name} · clic: alege alt agent` : "Alege din nomenclatorul de agenți"}
                  onClick={() => setChoosing({ kind: "partner" })} disabled={!editable || type.needs_source}
                >
                  <span>{partner?.name ?? "Alege"}</span><span aria-hidden="true">…</span>
                </button>
              </label>
            )}
            {hasPartner && contracts.length > 0 && (
              <label>Contract
                <select value={form.contract} onChange={set("contract")} disabled={!editable} required aria-invalid={!form.contract}>
                  {!form.contract && <option value="">Alege contractul</option>}
                  {contracts.map((c) => (
                    <option key={c.id} value={c.id}>{c.name} · {c.kind === "cash" ? "Numerar" : "Bancă"}{c.currency !== "MDL" ? ` · ${c.currency}` : ""}</option>
                  ))}
                </select>
              </label>
            )}
            {type.uses_lines && (
              <label>{isTransfer ? "Din depozit" : "Depozit"}
                <select value={form.warehouse} onChange={set("warehouse")} disabled={!editable}>
                  <option value="">Alege</option>
                  {realWarehouses(refs.warehouses).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
                </select>
              </label>
            )}
            {isTransfer && (
              <label>În depozit
                <select value={form.to_warehouse} onChange={set("to_warehouse")} disabled={!editable}>
                  <option value="">Alege</option>
                  {realWarehouses(refs.warehouses).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
                </select>
              </label>
            )}
            {hasCurrency && (
              <label>Valută
                <select value={form.currency || "MDL"} onChange={(e) => setForm({ ...form, currency: e.target.value, rate_manual: false, rate_type: "", rate: "" })} disabled={!editable || type.needs_source}>
                  <option value="MDL">Lei</option><option value="USD">USD</option><option value="EUR">EUR</option>
                </select>
              </label>
            )}
            {foreignDoc && (
              <RatePicker
                table={rateTable} currency={form.currency} type={rateType} rate={form.rate} disabled={!editable || type.needs_source}
                onChange={setRate}
              />
            )}
            {selling && (
              <label>Vânzător
                <select value={form.seller} onChange={set("seller")} disabled={!editable}>
                  <option value="">{doc ? "—" : "Eu"}</option>
                  {sellers.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                </select>
              </label>
            )}
            {isReceipt && (
              <>
                <label>Seria facturii<input aria-label="Seria facturii furnizorului" value={form.details?.original_series ?? ""} maxLength={20} onChange={(e) => setDetail("original_series", e.target.value)} disabled={!editable} /></label>
                <label>Numărul facturii<input aria-label="Numărul facturii furnizorului" value={form.details?.original_number ?? ""} maxLength={30} onChange={(e) => setDetail("original_number", e.target.value)} disabled={!editable} /></label>
                <label>Data facturii<DateInput aria-label="Data facturii furnizorului" value={form.details?.original_date ?? ""} onChange={(e) => setDetail("original_date", e.target.value)} disabled={!editable} /></label>
              </>
            )}
            {docType === "proforma" && (
              <label>Valabil până la<DateInput value={form.due_date} onChange={set("due_date")} disabled={!editable} title="Se tipărește pe cont: „Contul e valabil timp de … zile”" /></label>
            )}
            {(isInvoice || isReceipt) && (
              <label>Scadență<DateInput value={form.due_date} onChange={set("due_date")} disabled={!editable} title={isInvoice ? "Până când plătește clientul" : "Până când plătim furnizorului"} /></label>
            )}
            <label className={noteSpan}>Descriere<input value={form.note} onChange={set("note")} disabled={!editable} /></label>
          </div>
        </div>
        {hasPartner && (
          <aside className="client-panel" aria-label="Situația partenerului">
            <h3>{partner?.name ?? "Partener neales"}</h3>
            <dl>
              <dt>Sold</dt><dd>{money(partner?.balance)}</dd>
              {!buying && <><dt>Limită credit</dt><dd>{partner?.credit_limit ? money(partner.credit_limit) : "—"}</dd></>}
              {!buying && <><dt>Disponibil</dt><dd>{partner?.credit_limit ? money(Number(partner.credit_limit) - Number(partner.balance)) : "—"}</dd></>}
            </dl>
            {partner?.blocked && <p className="error">Partener blocat</p>}
            {warning && <p className={warning.tone === "warn" ? "client-warning warn" : "client-warning"} role="status">{warning.text}</p>}
            {contract && (contract.kind === "cash" || !(isInvoice || isReceipt)) && (
              <p className={contract.kind === "cash" ? "contract-note cash" : "contract-note"}>
                {contract.kind === "cash" ? "Contract pe numerar: documentul rămâne doar în DM, nu pleacă în 1C." : "Contract prin bancă: documentul pleacă în 1C."}
              </p>
            )}
            {docType === "invoice" && doc && doc.status !== "draft" && (
              <div className="efactura">
                <h3>e-Factura</h3>
                {!showFlow && <p>{doc.efactura?.label ?? "Netrimisă"}</p>}
                {!showFlow && doc.efactura?.seria && <p>{doc.efactura.seria} {doc.efactura.number}</p>}
                {doc.efactura?.state === "error" && <p className="muted">{doc.efactura.message}</p>}
                {!doc.efactura?.active && <label>Atașament PDF, opțional<input type="file" accept=".pdf,application/pdf" onChange={pickAttachment} /></label>}
                {!doc.efactura?.active && <button onClick={run("efactura-send", attachment ? { attachment } : undefined)}>Trimite la e-Factura</button>}
                {doc.efactura?.state === "sent" && <button onClick={run("efactura-refresh")}>Actualizează starea</button>}
                {doc.efactura?.number && <button onClick={guarded(() => downloadFile(`/api/documents/${doc.id}/efactura-pdf/`, `factura-${doc.efactura.seria}-${doc.efactura.number}.pdf`))}>PDF oficial</button>}
              </div>
            )}
          </aside>
        )}
      </header>

      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {supplierGap && <p className="client-warning warn" role="status">{supplierGap}</p>}
      {paying && (
        <PayingCard total={doc.total} paying={paying} accounts={refs.moneyAccounts} onPart={setPart} onConfirm={confirmPay} onCancel={() => setPaying(null)} />
      )}

      {isInventory && editable && (
        <form className="tools" onSubmit={(event) => { event.preventDefault(); scan(); }}>
          <button type="button" onClick={run("fill-inventory", { blind: false })}>Completează din stoc</button>
          <button type="button" onClick={run("fill-inventory", { blind: true })}>Numărătoare oarbă</button>
          <input aria-label="Scanează cod" placeholder="Scanează codul și apasă Enter" value={scanText} onChange={(e) => setScanText(e.target.value)} />
        </form>
      )}
      {isRevaluation && editable && (
        <form className="tools" onSubmit={(event) => { event.preventDefault(); scan(); }}>
          <input aria-label="Scanează seria" autoFocus placeholder="Scanează seria (sau codul produsului fără serii) și apasă Enter" value={scanText} onChange={(e) => setScanText(e.target.value)} />
          <button type="button" onClick={addLine}>+ Produs fără serii</button>
        </form>
      )}

      {ask && <AskCard ask={ask} onChange={setAsk} onSubmit={submitAsk} />}

      <div className="doc-body">
        {tab === "lines" && type.uses_lines && foreign.length > 0 && (
          <p className="muted price-rate">
            Prețurile scrise în valută se trec în lei la cursul
            <select
              aria-label="Cursul prețurilor în valută" value={priceType} disabled={!editable || !rateTable}
              title="Se aplică produselor adăugate de acum înainte; prețurile deja puse pe rânduri nu se schimbă"
              onChange={(e) => setDetail("price_rate_type", e.target.value)}
            >
              {(rateTable?.types ?? [{ key: priceType, name: "maib vinde" }]).filter((item) => item.key !== MANUAL).map((item) => <option key={item.key} value={item.key}>{item.name}</option>)}
            </select>
            din ziua documentului:
            {foreign.map((code) => ` 1 ${code} = ${priceRates?.[code] ? Number(priceRates[code]).toLocaleString("ro-MD", { minimumFractionDigits: 2, maximumFractionDigits: 4 }) : "?"} lei`).join(",")}.
          </p>
        )}
        {tab === "lines" && isQuote && (
          <div className="quote-tools" role="group" aria-label="Coloane în plus">
            <button type="button" className="toggle" aria-pressed={Boolean(quoteShow.stock)} onClick={() => toggleQuote("stock")} title="Stocul în depozitul ofertei și în total">Stoc</button>
            {seesCost && <button type="button" className="toggle" aria-pressed={Boolean(quoteShow.cost)} onClick={() => toggleQuote("cost")} title="Costul, câștigul și adaosul pe fiecare rând și câștigul total; nu apar pe tipar">Cost</button>}
            <button type="button" className="toggle" aria-pressed={Boolean(quoteShow.onec)} onClick={() => toggleQuote("onec")} title="Stocul din contabilitatea 1C">1C</button>
          </div>
        )}
        {tab === "lines" && type.uses_lines && (
          <div className="lines-area">
            <div className="scroll fill" onContextMenu={isTrade ? (e) => rowMenu(e, null) : undefined}>
              {isQuote ? (
                <QuoteLines
                  lines={lines} sums={amounts.rows} picked={picked} setLine={setLine} editable={editable} productOf={productOf}
                  onProduct={(index) => setChoosing({ kind: "products", index })} onAdd={addLine} onMenu={rowMenu} chosen={many} onPick={clickLine}
                  currency={foreignDoc ? form.currency : ""} market={market} rows={quoteRows} last={clientPrices}
                  show={{ ...quoteShow, cost: quoteShow.cost && seesCost }} own={ownShown} sort={quoteSort} onSort={sortQuote}
                  onMarket={seesCost ? (index) => setWatching(index) : undefined}
                />
              ) : isTrade ? (
                <TradeLines
                  docType={docType} lines={lines} sums={amounts.rows} picked={picked} setPicked={setPicked} setLine={setLine}
                  chosen={many} onPick={clickLine} hidden={isQuote ? [...hiddenCols, ...QUOTE_HIDDEN] : hiddenCols} onHead={columnMenu}
                  editable={editable} productOf={showCost || showLast ? withCost : productOf} showLast={showLast} serials={serialStates(lines, tracks)}
                  showAccounts={isReceipt && accountsOn} defaultAccount={form.details?.acc_debit || "217.1"} onProduct={(index) => setChoosing({ kind: "products", index })} onAdd={addLine}
                  margins={margins} showCost={showCost} onMenu={rowMenu} openDocument={refs.openDocument} currency={foreignDoc ? form.currency : ""}
                />
              ) : (
              <table className="lines">
                <thead><tr><th>Nr.</th>{isAssembly && <th>Rol</th>}<th>Produs</th>{isTransfer && <th className="num" title="Cât este acum în depozitul din care pleacă marfa">În {sourceName || "depozitul-sursă"}</th>}{isInventory && <th className="num">Scriptic</th>}<th className="num">{isInventory ? "Faptic" : "Cantitate"}</th><th>UM</th>{isInventory && <><th className="num">Diferență</th><th className="num" title="Costul unei unități găsite în plus, cu TVA">Cost pentru plus</th></>}{isAssembly && <th className="num" title="La manoperă: costul ei. La dezasamblare: ponderea fiecărei piese în cost.">{docType === "assembly" ? "Manoperă, lei" : "Pondere cost"}</th>}{isRevaluation && <>{editable && <th className="num" title="Costul de acum al unei bucăți, cu TVA">Cost acum</th>}<th className="num" title="Costul nou al unei bucăți, cu TVA. La seriile cu costuri diferite e media lor.">Cost nou</th></>}<th></th></tr></thead>
                <tbody>
                  {lines.map((item, i) => (
                    <tr key={i} data-line={i} className={picked === i ? "picked" : ""} onClick={() => setPicked(i)}>
                      <td>{i + 1}</td>
                      {isAssembly && (
                        <td>
                          <select aria-label="Rol" value={item.role || "consume"} onChange={(e) => setLine(i, { role: e.target.value })} disabled={!editable}>
                            <option value="consume">{docType === "assembly" ? "Componentă" : "Se desface"}</option>
                            <option value="produce">{docType === "assembly" ? "Rezultat" : "Piesă rezultată"}</option>
                          </select>
                        </td>
                      )}
                      <td>
                        <Picker label="Produs" value={item.product} options={productOptions(item.product)} onChange={(id) => pickProduct(i, id)} disabled={!editable} />
                      </td>
                      {isTransfer && <td className={`num ${inSource(item.product) != null && Number(item.qty) > inSource(item.product) ? "minus" : ""}`} title={inSource(item.product) != null && Number(item.qty) > inSource(item.product) ? "Ceri mai mult decât este în depozit" : ""}>{inSource(item.product) ?? "—"}</td>}
                      {isInventory && <td className="num">{item.book_qty === "" || item.book_qty === undefined ? "—" : Number(item.book_qty)}</td>}
                      <td><input aria-label="Cantitate" type="number" step="0.001" min={isInventory ? "0" : "0.001"} value={item.qty} onChange={(e) => setLine(i, { qty: e.target.value })} disabled={!editable || (isRevaluation && tracks(item))} title={isRevaluation && tracks(item) ? "Câte serii sunt în listă" : undefined} /></td>
                      <td>{productOf(item.product)?.unit ?? ""}</td>
                      {isInventory && (
                        <>
                          <td className={`num ${Number(item.qty) < Number(item.book_qty || 0) ? "minus" : ""}`}>{Number((Number(item.qty) - Number(item.book_qty || 0)).toFixed(3))}</td>
                          <td><input aria-label="Cost pentru plus" type="number" step="0.0001" min="0" value={item.price} onChange={(e) => setLine(i, { price: e.target.value })} disabled={!editable} /></td>
                        </>
                      )}
                      {isAssembly && (
                        <td><input aria-label="Cost sau pondere" type="number" step="0.01" min="0" value={item.price} onChange={(e) => setLine(i, { price: e.target.value })} disabled={!editable || (docType === "assembly" ? !(productOf(item.product)?.kind === "service") : item.role !== "produce")} /></td>
                      )}
                      {isRevaluation && (
                        <>
                          {editable && <td className="num muted">{nowCost(item) == null ? "—" : money(nowCost(item))}</td>}
                          <td>
                            <input
                              aria-label="Cost nou" type="number" step="0.01" min="0" value={item.price} onChange={(e) => setLine(i, { price: e.target.value })}
                              disabled={!editable || hasCosts(item.serials, item.costs)} title={hasCosts(item.serials, item.costs) ? "Media costurilor noi ale seriilor; costul fiecărei serii se scrie în dreapta" : undefined}
                            />
                          </td>
                        </>
                      )}
                      <td>{editable && <button title="Șterge linia" onClick={() => removeLine(i)} disabled={lines.length === 1 && !isInventory && !isRevaluation}>×</button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              )}
            </div>
            {showSerials && (
              <aside className="serial-panel" style={{ width: costPanel ? Math.max(serialWidth, 300) : serialWidth }}>
                <div className="serial-grip" role="separator" aria-orientation="vertical" aria-label="Lățimea listei de serii" title="Trage ca să lărgești lista de serii; dublu clic o readuce" onPointerDown={dragSerials} onDoubleClick={resetSerials} />
                <h3>Serii <button type="button" className="link" onClick={() => (serialWidth > 300 ? resetSerials() : setSerialWidth(panelWidth(520, 0, sectionRef.current?.clientWidth ?? window.innerWidth)))}>{serialWidth > 300 ? "Îngustează" : "Lărgește"}</button></h3>
                {isReceipt && editable && (
                  <button
                    type="button" className="toggle" aria-pressed={costPanel} onClick={toggleSerialCosts}
                    title={costPanel ? "Toate seriile revin la prețul rândului" : "Fiecare serie intră cu costul ei, de exemplu marfa second-hand"}
                  >Cost pe fiecare serie</button>
                )}
                <p className={`serial-count s-${serialCheck.state}`}>{serialCheck.count} din {Number(line.qty)}{serialCheck.state === "ok" ? " · în regulă" : ""}</p>
                {costPanel ? (
                  <SerialCosts
                    serials={line.serials} costs={line.costs ?? {}} price={line.price} current={isRevaluation ? nowCosts : null}
                    editable={editable} revalue={isRevaluation} onChange={changeCosts}
                  />
                ) : (
                  <textarea aria-label="Serii" rows="10" placeholder="O serie pe rând" value={line.serials} onChange={(e) => setLine(picked, { serials: serialLines(e.target.value) })} disabled={!editable} />
                )}
                {!editable && <SerialMargins rows={margins?.[String(line.id)]?.serials} />}
                {serialCheck.issues.length > 0 && (
                  <ul className="serial-issues" aria-label="Verificarea seriilor">
                    {serialCheck.issues.map((issue) => <li key={issue.text} className={`i-${issue.level}`}>{issue.text}</li>)}
                  </ul>
                )}
              </aside>
            )}
          </div>
        )}
        {tab === "lines" && !type.uses_lines && (
          <div className="card grid money-sum">
            {currencies.length > 1 && (
              <label>Valută
                <select value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value })} disabled={!editable}>
                  {currencies.map((c) => <option key={c} value={c}>{c === "MDL" ? "Lei" : c}</option>)}
                </select>
              </label>
            )}
            {form.currency && form.currency !== "MDL" ? (
              <>
                <label>Sumă în {form.currency}<input type="number" step="0.01" min="0.01" value={form.amount_currency} onChange={set("amount_currency")} disabled={!editable} /></label>
                <RatePicker table={rateTable} currency={form.currency} type={rateType} rate={form.rate} disabled={!editable} onChange={setRate} />
                <p className="muted wide money-lei">
                  În lei: <b>{docRate ? money(Math.round(Number(form.amount_currency || 0) * docRate * 100) / 100) : "—"}</b>
                  {!docRate && " · tipul ales nu are curs în această zi: alege altul sau „Scris de mână”"}
                </p>
              </>
            ) : (
              <label>Sumă{currencies.length > 1 ? " în lei" : ""}<input type="number" step="0.01" min="0.01" value={form.total} onChange={set("total")} disabled={!editable} /></label>
            )}
          </div>
        )}
        {tab === "lines" && docType === "cash_in" && (
          <OpenInvoices
            partner={form.partner} editable={editable} onOpen={refs.openDocument}
            onPick={(row) => setForm((f) => ({
              ...f, ...(f.currency && f.currency !== "MDL" ? {} : { total: row.left }),
              note: f.note?.includes(row.number) ? f.note : [f.note, `Încasare pentru ${row.number}`].filter(Boolean).join("; ").slice(0, 250),
            }))}
          />
        )}
        {tab === "history" && doc && <DocHistory docId={doc.id} version={refs.version} onOpen={refs.openDocument} rateNote={foreignNote(doc)} />}
        {tab === "onec" && doc && seesOnec && <DocPostings docId={doc.id} version={refs.version} />}
        {tab === "doc" && (
          <div className="card grid details">
            {isReceipt && <OriginalDocument details={form.details} set={setDetail} editable={editable} incoming={doc?.incoming} onOpenIncoming={refs.actions?.incoming} />}
            {isReceipt && (
              <ReceiptCosts
                details={form.details ?? {}} setDetails={setDetails} editable={editable} partners={refs.partners} goods={amounts.gross}
                onPickPartner={(index) => setChoosing({ kind: "partner", target: "cost", index })}
              />
            )}
            {docType === "reservation" && <label>Valabilă până la<DateInput value={form.due_date} onChange={set("due_date")} disabled={!editable} /></label>}
            {docType === "invoice" && <OnecSummary summary={flow?.summary} />}
            {docType === "invoice" && (
              <InvoiceMoney
                details={form.details} setDetails={setDetails} editable={editable} doc={doc} margins={margins} partners={refs.partners} rateTable={rateTable}
                onPickPartner={() => setChoosing({ kind: "partner", target: "expense" })} onOpenDocument={refs.openDocument}
              />
            )}
            {docType === "invoice" && <Transport details={form.details} set={setDetail} editable={editable} />}
            {/* Pe factura si pe intrare starea o arata stampila si banda; aici ramane doar ce nu se vede altundeva. */}
            {(!(isInvoice || isReceipt) || doc?.is_auto || doc?.source) && (
              <dl className="facts wide">
                {!(isInvoice || isReceipt) && <><dt>Stare</dt><dd>{STATUS[doc?.status ?? "draft"]}</dd></>}
                <dt>Generat automat</dt><dd>{doc?.is_auto ? "Da" : "Nu"}</dd>
                <dt>Document de bază</dt>
                <dd>{doc?.source ? <button onClick={() => refs.openSource(doc.source)}>Deschide documentul de bază</button> : "—"}</dd>
              </dl>
            )}
          </div>
        )}
      </div>

      <nav className="doc-tabs" aria-label="File document">
        <button className={tab === "lines" ? "active" : ""} onClick={() => setTab("lines")}>{type.uses_lines ? "Linii" : "Sumă"}</button>
        <button className={tab === "doc" ? "active" : ""} onClick={() => setTab("doc")}>Document</button>
        {doc && <button className={tab === "history" ? "active" : ""} onClick={() => setTab("history")}>Istoric</button>}
        {doc && seesOnec && <button className={tab === "onec" ? "active" : ""} onClick={() => setTab("onec")}>1C</button>}
        {type.uses_lines && tab === "lines" && lines.length > 0 && (
          <input
            ref={findBox} type="search" className="find-line" aria-label="Caută în rânduri" title="Ctrl+F; Enter sare la următorul" placeholder="Caută în rânduri"
            value={find} onChange={(e) => setFind(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); jump(); } }}
          />
        )}
        {(isReceipt || isInvoice) && <button type="button" className="toggle side" onClick={() => setAccounting(true)} title={isReceipt ? "Conturile la care merge această intrare în 1C" : "Conturile la care merge această factură în 1C"}>Setări contabile</button>}
        {isReceipt && tab === "lines" && (
          <button type="button" className="toggle" aria-pressed={showLast} onClick={toggleLast} title="Arată pe fiecare rând prețul de pe ultima intrare a produsului">Ultimul preț de achiziție</button>
        )}
      </nav>
      <footer className="doc-foot">
        {/* Pasul principal e primul si evidentiat: inregistrarea cat documentul e ciorna, apoi OK. */}
        {canPost && <button className="primary" onClick={run("post")} title="Ctrl+Enter">Înregistrează</button>}
        {editable && <button onClick={saveNow} title="Ctrl+S">Salvează</button>}
        {/* La oferta si la cont fereastra se inchide cu × sau Esc; OK si Inchide ar fi butoane in plus. */}
        {!isQuote && <button className={canPost ? "" : "primary"} onClick={ok} title="Salvează și închide">OK</button>}
        {!isQuote && <button onClick={() => onClose()} title="Esc">Închide</button>}
        {nextSteps.map((item, index) => (
          <button key={item.code} className={!canPost && index === 0 ? "primary" : ""} onClick={derive(item.code)}
            title={canPost ? `Înregistrează documentul și creează ${item.title.toLowerCase()} din el` : `Creează ${item.title.toLowerCase()} din acest document`}>
            Creează {item.title.toLowerCase()}
          </button>
        ))}
        {editable && inFlow && doc?.status !== "posted" && <button onClick={run("to-warehouse")} title="Depozitarul scanează seriile, apoi documentul se întoarce pentru înregistrare">Trimite la depozit</button>}
        {doc?.status === "posted" && isInvoice && !doc.paid && <button onClick={startPaying} title="Creează încasarea pentru această factură">Marchează plătită</button>}
        {(doc || isQuote) && <button onClick={print} title={isQuote && canPost ? "Înregistrează și tipărește (Ctrl+P)" : "Ctrl+P"}>Tipărește</button>}
        {type.uses_lines && editable && !isTrade && !isRevaluation && <button onClick={addLine}>+ Linie</button>}
        {moreItems.length > 0 && (
          <button
            type="button" aria-haspopup="menu" title="Celelalte acțiuni ale documentului"
            onClick={(event) => { const place = event.currentTarget.getBoundingClientRect(); setMenu({ x: place.left, y: place.top - 8 - moreItems.length * 34, items: moreItems }); }}
          >⋯ Mai multe</button>
        )}
        <span className="spacer" />
        {isInventory && doc && doc.status !== "draft" && <div className="sum"><span className="grand">Diferență <b>{money(doc.total)}</b></span></div>}
        {isAssembly && doc && doc.status !== "draft" && <div className="sum"><span className="grand">Cost {docType === "assembly" ? "produs" : "piese"} <b>{money(doc.total)}</b></span></div>}
        {isRevaluation && <div className="sum"><span className="grand" title="Costul nou al mărfii din document, cu TVA">Valoare nouă <b>{money(doc && doc.status !== "draft" ? doc.total : docTotals(lines.map(withCurrent)).gross)}</b></span></div>}
        {isTransfer || isInventory || isAssembly || isRevaluation ? null : type.uses_lines
          ? <div className="sum">{foreignDoc && <span>Total {form.currency} <b>{money(amounts.foreign)}</b></span>}{amounts.discount > 0 && <span>Reducere <b>{money(amounts.discount)}</b></span>}<span>Fără TVA <b>{money(amounts.net)}</b></span>{isReceipt && costsTotal(form.details) > 0 && <span title="Transport, vamă: intră în costul mărfii, nu în totalul facturii furnizorului">Cheltuieli <b>{money(costsTotal(form.details))}</b></span>}<span>TVA <b>{money(amounts.vat)}</b></span>{isQuote && quoteShow.cost && seesCost && <span className={quoteProfit < 0 ? "minus" : ""} title="Suma minus costul tuturor rândurilor; nu apare pe tipar">Câștig <b>{money(quoteProfit)}</b></span>}<span className="grand">Total{foreignDoc ? " lei" : ""} <b>{money(amounts.gross)}</b></span></div>
          : form.currency && form.currency !== "MDL"
            ? <div className="sum"><span>{form.currency} <b>{money(form.amount_currency || 0)}</b></span><span className="grand">În lei <b>{docRate ? money(Math.round(Number(form.amount_currency || 0) * docRate * 100) / 100) : "—"}</b></span></div>
            : <div className="sum"><span className="grand">Total <b>{money(form.total)}</b></span></div>}
      </footer>
      {undo && (
        <div className="undo-toast" role="status"><span>{undo.label}</span><button type="button" className="link" onClick={bringBack}>Anulează</button></div>
      )}
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {accounting && <AccountingDialog kind={isInvoice ? "sale" : "purchase"} details={form.details ?? {}} setDetails={setDetails} editable={editable} showAccounts={accountsOn} setShowAccounts={setShowAccounts} onClose={() => setAccounting(false)} />}
      {choosing?.kind === "partner" && (
        <PartnerDialog
          partners={refs.partners} value={choosing.target === "expense" ? form.details?.exp_partner : choosing.target === "cost" ? costRows(form.details)[choosing.index]?.partner : form.partner}
          title={choosing.target === "expense" || choosing.target === "cost" ? "Cui datorăm cheltuiala" : isReceipt || docType === "vendor_return" ? "Alege furnizorul" : "Alege agentul"}
          onPick={(id) => {
            if (choosing.target === "expense") setDetails({ exp_partner: id, exp_contract: "" });
            else if (choosing.target === "cost") setDetails({ costs: costRows(form.details).map((row, at) => (at === choosing.index ? { ...row, partner: id } : row)) });
            else setForm({ ...form, partner: id, contract: "" });
            setChoosing(null);
          }} onClose={() => setChoosing(null)}
          onChanged={refs.bump}
        />
      )}
      {watching != null && lines[watching] && productOf(lines[watching].product) && (
        <CompetitorDialog
          product={productOf(lines[watching].product)} price={lines[watching].list_price} editable={editable}
          onClose={() => setWatching(null)}
          onChanged={() => loadMarket([lines[watching].product]).catch(() => {})}
          onSetPrice={(value) => {
            const line = lines[watching];
            const percent = line.pct ?? percentOf(line.list_price, line.price);
            setLine(watching, { list_price: String(value), price: specialFrom(value, percent) });
            setWatching(null);
            setNotice("Prețul din piață a fost pus pe rând; reducerea a rămas.");
          }}
          setLabel="Pune acest preț pe rândul ofertei"
        />
      )}
      {ruleOpen && <QuoteRule rule={quoteRule} onClose={() => setRuleOpen(false)} onSaved={(next) => { setQuoteRule(next); setRuleOpen(false); setNotice("Regula a fost salvată. „Recalculează prețurile din piață” o pune pe rândurile acestui document."); }} />}
      {choosing?.kind === "products" && (
        <ProductDialog
          products={refs.products} single={choosing.index != null} buying={!selling} priceOf={selling ? sellPrice : undefined}
          quote={isQuote} seesCost={canSee(refs.me, "products")}
          onAdd={addProducts} onClose={() => setChoosing(null)} onChanged={refs.bump}
        />
      )}
    </section>
  );
}
