import { printDocuments } from "../../lib/printDirect.js";
import { DateInput } from "../../components/DateInput.jsx";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { request } from "../../lib/api.js";
import { DetailPane, Mark, useRowList, useUndo } from "../../components/RowList.jsx";
import { SortHeader } from "../../components/SortHeader.jsx";
import { useRemembered } from "../../lib/listPrefs.js";
import { useSorted } from "../../lib/sort.js";
import { workDate } from "../../lib/workDate.js";
import { foreignNote } from "./lines.js";
import { PERIODS, STATES, inState, periodOf, stateCounts, totalsByType, withoutCommon } from "./journalView.js";
import { STATUS, STATUS_ICON } from "./status.js";
import { useList } from "../../hooks/useList.js";
import { money, quarter } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { Picker } from "../../components/Picker.jsx";
import { confirmAction } from "../../components/Confirm.jsx";
import { ContextMenu } from "../../components/ContextMenu.jsx";
import { realWarehouses } from "../setup/Warehouses.jsx";
import { shownDate as day } from "../../lib/dateText.js";

/* Filele jurnalului general (ca „Журнал всех документов” din TN), pe domenii. */
export const GENERAL_TABS = [
  ["all", "Toate", {}],
  ["sales", "Cumpărători", { doc_types: "offer,proforma,reservation,invoice,client_return" }],
  ["vendors", "Furnizori", { doc_types: "receipt,vendor_return" }],
  ["stock", "Depozit", { doc_types: "transfer,inventory,assembly,disassembly" }],
  ["money", "Casă și bancă", { doc_types: "cash_in,cash_out,money_move,payment_order" }],
];

/* Filele jurnalului pe clienti (ca „Журнал документов по клиенту” din TN), pe tipuri de document. */
export const CLIENT_TABS = [
  ["all", "Toate", { with_partner: "1" }],
  ["invoice", "Facturi", { doc_type: "invoice" }],
  ["cash_in", "Încasări", { doc_type: "cash_in", money_kind: "cash" }],
  ["cash_out", "Plăți", { doc_type: "cash_out", money_kind: "cash" }],
  ["bank_in", "Bancă încasare", { doc_type: "cash_in", money_kind: "bank" }],
  ["bank_out", "Bancă plată", { doc_types: "cash_out,payment_order", money_kind: "bank" }],
  ["reservation", "Rezervări", { doc_type: "reservation" }],
  ["proforma", "Conturi de plată", { doc_type: "proforma" }],
  ["offer", "Oferte", { doc_type: "offer" }],
  ["returns", "Retururi", { doc_types: "client_return,vendor_return" }],
  ["receipt", "Intrări marfă", { doc_type: "receipt" }],
];

/** Ora documentului: cand a fost inregistrat, altfel cand a fost creat. */
export function docTime(row) {
  const value = row.posted_at || row.created_at;
  if (!value) return "";
  const when = new Date(value);
  return Number.isNaN(when.getTime()) ? "" : when.toLocaleTimeString("ro-MD", { hour: "2-digit", minute: "2-digit" });
}

/** Meniul de clic dreapta pe un document din jurnal. Aceleasi reguli ca butoanele de sus si ca fereastra documentului. */
export function journalActions(doc, type, handlers) {
  const draft = doc.status === "draft";
  const posted = doc.status === "posted";
  const invoice = doc.doc_type === "invoice";
  const item = (label, name, more = {}) => ({ label, onSelect: () => handlers[name]?.(), ...more });
  const groups = [
    [
      item("Deschide", "open"),
      item("Înregistrează", "post", { disabled: !draft }),
      item("Anulează înregistrarea", "unpost", { disabled: !posted || Boolean(doc.paid) || Boolean(doc.is_auto) }),
    ],
    [
      ...(draft ? [] : (type?.derives ?? [])).map((next) => ({ label: `Creează: ${next.title}`, onSelect: () => handlers.derive?.(next.code) })),
      ...(!doc.is_auto && !type?.needs_source ? [item("Copiază", "copy")] : []),
    ],
    [
      ...(invoice && posted && !doc.paid ? [item("Marchează plătită", "pay")] : []),
      ...(doc.paid ? [item("Anulează plata", "unpay")] : []),
      ...(doc.doc_type === "receipt" && posted ? [item("Plătește furnizorul", "payVendor")] : []),
      ...(invoice && posted && !doc.efactura?.active ? [item("Trimite la e-Factura", "efactura")] : []),
    ],
    [
      item("Tipărește", "print"),
      ...(invoice && !draft ? [item("Certificat de garanție", "warranty")] : []),
    ],
    [
      ...(doc.partner ? [item("Fișa partenerului", "partnerCard")] : []),
      ...(doc.partner && handlers.filterPartner ? [item("Doar acest partener", "filterPartner")] : []),
      ...(doc.source ? [item("Documentul de bază", "source")] : []),
    ],
    [item("Șterge", "remove", { danger: true, disabled: !draft })],
  ];
  return groups.filter((group) => group.length).flatMap((group, index) => (index ? ["-", ...group] : group));
}

/** Lista butonului „Nou”: tipurile pe care rolul le poate crea direct. */
export function newDocumentItems(types, access, open) {
  return types
    .filter((type) => !type.needs_source && access?.documents?.includes(type.code))
    .map((type) => ({ label: type.new_title, onSelect: () => open(type.code) }));
}

/** Meniul pentru mai multe documente alese. */
export function bulkActions(docs, handlers) {
  const drafts = docs.filter((doc) => doc.status === "draft" && !doc.is_auto);
  const posted = docs.filter((doc) => doc.status === "posted" && !doc.paid && !doc.is_auto);
  return [
    { label: `Înregistrează ${drafts.length} ciorne`, disabled: !drafts.length, onSelect: () => handlers.post?.(drafts) },
    { label: `Anulează înregistrarea la ${posted.length}`, disabled: !posted.length, onSelect: () => handlers.unpost?.(posted) },
    "-",
    { label: `Tipărește ${docs.length}`, onSelect: () => handlers.print?.(docs) },
    "-",
    { label: `Șterge ${drafts.length} ciorne`, danger: true, disabled: !drafts.length, onSelect: () => handlers.remove?.(drafts) },
  ];
}

/** Bara de sub jurnal: doar actiunile care se pot face cu documentele alese, cu numarul lor cand sunt mai multe. */
export function selectionActions(docs, handlers) {
  const drafts = docs.filter((doc) => doc.status === "draft" && !doc.is_auto);
  const posted = docs.filter((doc) => doc.status === "posted" && !doc.paid && !doc.is_auto);
  const many = docs.length > 1;
  return [
    docs.length === 1 && { label: "Deschide", keys: "Enter", onSelect: () => handlers.open(docs[0]) },
    drafts.length > 0 && { label: many ? `Înregistrează ${drafts.length}` : "Înregistrează", onSelect: () => handlers.post(drafts) },
    posted.length > 0 && { label: many ? `Anulează înregistrarea la ${posted.length}` : "Anulează înregistrarea", onSelect: () => handlers.unpost(posted) },
    drafts.length > 0 && { label: many ? `Șterge ${drafts.length}` : "Șterge", danger: true, onSelect: () => handlers.remove(drafts) },
  ].filter(Boolean);
}

/** Selectia ca in Windows: clic = un rand, Ctrl = adauga sau scoate, Shift = de la ultimul rand ales pana aici. */
export function pickRows(ids, chosen, anchor, id, { ctrl = false, shift = false } = {}) {
  if (shift && anchor != null && ids.includes(anchor)) {
    const [from, to] = [ids.indexOf(anchor), ids.indexOf(id)].sort((x, y) => x - y);
    return { chosen: ids.slice(from, to + 1), anchor };
  }
  if (ctrl) return { chosen: chosen.includes(id) ? chosen.filter((other) => other !== id) : [...chosen, id], anchor: id };
  return { chosen: [id], anchor: id };
}


const NONE = new Set();

/* Randurile unui document, aratate langa jurnal fara sa-l deschizi. */
function DocPreview({ row, title, onOpen }) {
  const { rows: doc, error } = useList(`/api/documents/${row.id}/`);
  const lines = doc.lines ?? [];
  return (
    <DetailPane label="Previzualizarea documentului">
      <h3>{title} {row.number || "ciornă"}</h3>
      <p className="muted">{day(row.date)}{row.partner_name ? ` · ${row.partner_name}` : ""}</p>
      {error && <p className="error" role="alert">{error}</p>}
      {lines.length > 0 && (
        <table className="preview-lines">
          <thead><tr><th>Produs</th><th className="num">Cant.</th><th className="num">Total</th></tr></thead>
          <tbody>
            {lines.map((line) => (
              <tr key={line.id}><td>{line.product_name}</td><td className="num">{Number(line.qty)}</td><td className="num">{money(Number(line.amount) + Number(line.vat_amount))}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      {doc.id === row.id && !lines.length && <p className="muted">{row.note || "Documentul nu are rânduri."}</p>}
      <dl>
        <dt>Total</dt><dd>{money(row.total)}</dd>
        {foreignNote(row) && <><dt>Valută și curs</dt><dd>{foreignNote(row)}</dd></>}
        {row.seller_name && <><dt>Vânzător</dt><dd>{row.seller_name}</dd></>}
        {row.note && lines.length > 0 && <><dt>Descriere</dt><dd>{row.note}</dd></>}
      </dl>
      <div className="detail-actions"><button type="button" className="primary" onClick={onOpen}>Deschide</button></div>
    </DetailPane>
  );
}

/** Jurnalul documentelor. Trei feluri:
    - docType: jurnalul unui singur tip (din meniul Jurnale);
    - mode "general": toate documentele, cu file pe domenii, depozit si cautare;
    - mode "clients": documentele cu partener, cu file pe tipuri, clientul, contractul si soldul lui.
    Perioada, fila, starea, sortarea, coloanele si filtrele salvate se tin pe cont. */
export function Journal({ docType, mode = "general", partnerId, start }) {
  const refs = useRefs();
  const clients = !docType && mode === "clients";
  const tabs = docType ? null : clients ? CLIENT_TABS : GENERAL_TABS;
  const key = docType ? `journal-${docType}` : `journal-${mode}`;
  const [preset, setPreset] = useRemembered(key, "preset", "quarter");
  const [custom, setCustom] = useRemembered(key, "period", quarter());
  const [from, to] = preset === "custom" ? custom : periodOf(preset, workDate());
  const setPeriod = (next) => { setCustom(next); setPreset("custom"); };
  const [tab, setTab] = useRemembered(key, "tab", "all");
  const [state, setState] = useRemembered(key, "state", "");
  const [filters, setFilters] = useRemembered(key, "filters", []);
  const [showPreview, setShowPreview] = useRemembered(key, "preview", false);
  /* Jurnalul deschis din fisa unui partener ramane pe el; altfel partenerul ales se tine minte. */
  const [savedPartner, setSavedPartner] = useRemembered(key, "partner", "");
  const partner = partnerId ?? savedPartner;
  const setPartner = partnerId ? () => {} : setSavedPartner;
  const [company, setCompany] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const [contract, setContract] = useState("");
  const [seller, setSeller] = useState("");
  const [text, setText] = useState("");
  const [item, setItem] = useState("");
  const [menu, setMenu] = useState(null);
  const [naming, setNaming] = useState(null);
  const undo = useUndo();
  // Deschis dintr-un raport: „arată documentele” pune partenerul, produsul, starea si perioada cifrei pe care s-a dat clic.
  const asked = start?.asked;
  useEffect(() => {
    if (!asked) return;
    if (start.from && start.to) setPeriod([start.from, start.to]); else if (start.preset) setPreset(start.preset);
    setTab(start.tab ?? "all");
    setState(start.state ?? "");
    if (!partnerId) setPartner(start.partner ?? "");
    setItem(start.item ?? "");
    setText("");
    setSeller("");
  }, [asked]);  
  const current = tabs?.find(([code]) => code === tab) ?? tabs?.[0];
  const params = new URLSearchParams({ date_from: from, date_to: to });
  if (docType) params.set("doc_type", docType);
  if (current) Object.entries(current[2]).forEach(([name, value]) => params.set(name, value));
  if (company) params.set("company", company);
  if ((clients || docType || start?.partner) && partner) params.set("partner", partner);
  if (clients && partner && contract) params.set("contract", contract);
  if (!clients && warehouse) params.set("warehouse", warehouse);
  if (text.trim()) params.set("q", text.trim());
  if (item.trim()) params.set("item", item.trim());
  const query = String(params);
  const { rows: loaded, error, setError, reload } = useList(`/api/documents/?${query}`, refs.version);
  const contracts = useList(clients && partner ? `/api/contracts/?partner=${partner}` : null).rows;
  const balance = useList(
    clients && partner ? `/api/partners/${partner}/statement/?date_from=${from}&date_to=${to}` : null, refs.version,
  ).rows;
  // Jurnalul se reciteste singur la cateva minute; documentele aparute intre timp se vad marcate pana la urmatoarea citire.
  useEffect(() => {
    const timer = setInterval(reload, 180000);
    return () => clearInterval(timer);
  }, [reload]);
  const known = useRef(null);
  const [fresh, setFresh] = useState(NONE);
  useEffect(() => {
    const ids = loaded.map((row) => row.id);
    const before = known.current;
    // Prima citire dupa schimbarea filtrelor nu marcheaza nimic: raspunsul poate fi inca al filtrelor dinainte.
    const same = before && before.query === query;
    setFresh(same && before.settled ? new Set(ids.filter((id) => !before.ids.has(id))) : NONE);
    known.current = { ids: new Set(ids), query, settled: Boolean(same) };
  }, [loaded]);

  const typeTitle = (code) => refs.types.find((t) => t.code === code)?.title ?? code;
  const type = refs.types.find((t) => t.code === docType);
  const live = loaded.filter((row) => !undo.hidden.has(row.id));
  const sellers = [...new Map(live.filter((row) => row.seller).map((row) => [row.seller, row.seller_name || "—"])).entries()];
  const mine = seller ? live.filter((row) => String(row.seller) === String(seller)) : live;
  const counts = stateCounts(mine);
  const shown = mine.filter((row) => inState(row, state)).map((row) => ({ ...row, type_title: typeTitle(row.doc_type), stage_label: row.stage?.label ?? STATUS[row.status] }));
  const table = useSorted(shown, "", undefined, key);
  const rows = table.rows;
  const withContract = rows.some((row) => row.contract);
  const partnerOptions = useMemo(() => refs.partners.map((p) => ({ value: p.id, label: p.name, hint: p.fiscal_code })), [refs.partners]);

  /* O actiune pe unul sau mai multe documente, in ordinea datei; ce nu a mers se spune la sfarsit, restul raman facute. */
  const each = async (docs, work) => {
    const failed = [];
    for (const row of [...docs].sort((x, y) => (x.date < y.date ? -1 : x.date > y.date ? 1 : x.id - y.id))) {
      try {
        await work(row);
      } catch (e) {
        failed.push(`${typeTitle(row.doc_type)} ${row.number || "ciornă"}: ${e.message}`);
      }
    }
    refs.bump();
    setError(failed.join(" · "));
  };
  const name = (docs) => (docs.length === 1 ? `${typeTitle(docs[0].doc_type)} ${docs[0].number || "fără număr"}` : `${docs.length} documente`);
  const call = (row, action, body) => request(`/api/documents/${row.id}/${action}/`, { method: "POST", body });
  const post = (docs) => each(docs, (row) => call(row, "post"));
  const unpost = async (docs) => {
    if (!(await confirmAction({
      title: "Anulezi înregistrarea?", message: `${name(docs)}: redevine ciornă, iar mișcările de stoc și de bani se scot până la o nouă înregistrare.`,
      confirm: "Anulează înregistrarea", danger: true,
    }))) return;
    await each(docs, (row) => call(row, "unpost"));
  };
  // Ciornele sterse dispar imediat; stergerea adevarata se face peste cateva secunde, daca nu apesi „Anulează”.
  const remove = (docs) => {
    list.clear();
    undo.later(docs, () => each(docs, (row) => request(`/api/documents/${row.id}/`, { method: "DELETE" })), `${name(docs)}: ${docs.length === 1 ? "ciorna a fost ștearsă" : "ciornele au fost șterse"}.`);
  };
  // Toate documentele bifate pleaca intr-o singura fereastra de tipar, fiecare de la pagina noua.
  const print = (docs) => printDocuments(docs.map((row) => row.id), refs.me).catch((e) => setError(e.message));
  const openNew = async (row, action, body) => {
    try {
      const created = await call(row, action, body);
      refs.bump();
      refs.openDocument(created.doc_type, created.id);
    } catch (e) {
      setError(e.message);
    }
  };
  const pay = async (docs) => {
    const sum = docs.reduce((all, row) => all + Number(row.total), 0);
    if (!(await confirmAction({
      title: docs.length === 1 ? "Marchezi factura plătită?" : `Marchezi ${docs.length} facturi plătite?`, confirm: "Marchează plătit",
      message: `Se ${docs.length === 1 ? "creează încasarea" : "creează încasările"} pentru ${money(sum)} lei în contul implicit. Pentru alt cont sau plată împărțită, deschide factura.`,
    }))) return;
    await each(docs, (row) => call(row, "pay", { parts: [] }));
  };
  const unpay = async (row) => {
    if (!(await confirmAction({
      title: "Anulezi plata?", message: "Încasările create automat pentru această factură se șterg, iar factura redevine neplătită.",
      confirm: "Anulează plata", danger: true,
    }))) return;
    await each([row], (one) => call(one, "unpay"));
  };
  const sendEfactura = async (docs) => {
    if (!(await confirmAction({
      title: docs.length === 1 ? "Trimiți factura la e-Factura?" : `Trimiți ${docs.length} facturi la e-Factura?`, confirm: "Trimite la SFS",
      message: `${name(docs)}: ${docs.length === 1 ? "pleacă" : "pleacă"} la SFS și ${docs.length === 1 ? "ajunge" : "ajung"} la client. După semnare nu se mai poate modifica, doar anula prin SFS.`,
    }))) return;
    await each(docs, (row) => call(row, "efactura-send"));
  };
  /* Documentul nou porneste cu partenerul ales in jurnal. */
  const startWith = partner ? { partner: Number(partner), contract: contract ? Number(contract) : "" } : undefined;
  const creatable = newDocumentItems(refs.types, refs.me, (code) => refs.openDocument(code, null, startWith));
  const fresher = type && !type.needs_source && refs.me?.documents?.includes(docType) ? () => refs.openDocument(docType, null, startWith) : undefined;
  const single = (row) => withoutCommon(journalActions(row, refs.types.find((t) => t.code === row.doc_type), {
    post: () => post([row]),
    unpost: () => unpost([row]),
    derive: (code) => openNew(row, "derive", { doc_type: code }),
    pay: () => pay([row]),
    unpay: () => unpay(row),
    payVendor: () => refs.openDocument("cash_out", null, {
      company: row.company, partner: row.partner, contract: row.contract ?? "", total: row.total,
      note: `Plată pentru ${typeTitle(row.doc_type)} ${row.number}`,
    }),
    efactura: () => sendEfactura([row]),
    print: () => print([row]),
    warranty: () => refs.openPrint(row.id, `Garanție ${row.number}`, "warranty").catch((e) => setError(e.message)),
    partnerCard: () => refs.actions.clientCard({ id: row.partner, name: row.partner_name }),
    filterPartner: (clients || docType) && String(partner) !== String(row.partner) ? () => { setPartner(row.partner); setContract(""); } : null,
    source: () => refs.openSource(row.source),
  }));
  const bulk = (docs) => {
    const unpaid = docs.filter((row) => row.doc_type === "invoice" && row.status === "posted" && !row.paid);
    const unsent = docs.filter((row) => row.doc_type === "invoice" && row.status === "posted" && !row.efactura?.active);
    return [
      ...bulkActions(docs, { post, unpost, print }).filter((entry) => entry === "-" || !entry.label.startsWith("Șterge")).slice(0, 4),
      ...(unpaid.length ? ["-", { label: `Marchează plătite ${unpaid.length} facturi`, onSelect: () => pay(unpaid) }] : []),
      ...(unsent.length ? [{ label: `Trimite la e-Factura ${unsent.length} facturi`, onSelect: () => sendEfactura(unsent) }] : []),
    ];
  };
  const list = useRowList({
    rows,
    name: key,
    title: docType ? `Jurnal: ${type?.title ?? docType}` : clients ? "Jurnal pe parteneri" : "Jurnal general",
    newLabel: type?.new_title ?? "Nou",
    open: (row) => refs.openDocument(row.doc_type, row.id),
    create: fresher,
    copy: (row) => (!row.is_auto && !refs.types.find((t) => t.code === row.doc_type)?.needs_source ? openNew(row, "copy") : setError("Acest document nu se poate copia.")),
    remove,
    canRemove: (row) => row.status === "draft" && !row.is_auto,
    extra: (row, group) => (group.length > 1 ? bulk(group) : single(row)),
  });
  const chosenDocs = list.chosen;
  const one = chosenDocs.length === 1 ? chosenDocs[0] : null;
  const newMenu = (event) => {
    const box = event.currentTarget.getBoundingClientRect();
    setMenu({ x: box.left, y: box.bottom + 4, items: creatable });
  };
  // Filtrele salvate: tot ce e ales acum (fila, starea, perioada, partenerul, cautarile), sub un nume.
  const applyFilter = (saved) => {
    setTab(saved.tab ?? "all");
    setState(saved.state ?? "");
    if (saved.preset === "custom" && saved.period) setPeriod(saved.period); else setPreset(saved.preset ?? "quarter");
    if (!partnerId) setPartner(saved.partner ?? "");
    setText(saved.text ?? "");
    setItem(saved.item ?? "");
    setSeller(saved.seller ?? "");
  };
  const saveFilter = (event) => {
    event.preventDefault();
    const title = naming.trim().slice(0, 40);
    if (!title) return;
    const saved = { name: title, tab, state, preset, ...(preset === "custom" ? { period: custom } : {}), partner: partnerId ? "" : partner, text, item, seller };
    setFilters([...filters.filter((entry) => entry.name !== title), saved].slice(-12));
    setNaming(null);
  };
  const filterMenu = (event) => {
    const box = event.currentTarget.getBoundingClientRect();
    setMenu({ x: box.left, y: box.bottom + 4, items: [
      ...filters.map((saved) => ({ label: saved.name, onSelect: () => applyFilter(saved) })),
      ...(filters.length ? ["-"] : []),
      { label: "Salvează filtrul de acum…", onSelect: () => setNaming("") },
      ...(filters.length ? ["-", ...filters.map((saved) => ({ label: `Șterge „${saved.name}”`, danger: true, onSelect: () => setFilters(filters.filter((entry) => entry.name !== saved.name)) }))] : []),
    ] });
  };
  // Filtrele mai rare (firma, depozitul, vanzatorul, produsul sau seria) stau sub „Mai multe filtre”: jurnalul incepe
  // cu un singur rand de unelte. Cand unul e ales, randul ramane deschis si butonul arata cate sunt.
  const extraFilters = [company && refs.companies.length > 1, warehouse, seller, item].filter(Boolean).length;
  const [moreFilters, setMoreFilters] = useState(false);
  const showMore = moreFilters || extraFilters > 0;
  const foot = selectionActions(chosenDocs, { open: (row) => refs.openDocument(row.doc_type, row.id), post, unpost, remove });
  const total = rows.reduce((sum, row) => sum + Number(row.total), 0);
  const groups = totalsByType(rows, typeTitle);

  return (
    <section className="content full journal" onKeyDown={list.keys}>
      <div className="tools">
        {fresher && <button className="primary" title="Insert" onClick={fresher}>Nou</button>}
        {!docType && creatable.length > 0 && <button className="primary" aria-haspopup="menu" onClick={newMenu}>Nou ▾</button>}
        <div className="toggles" role="group" aria-label="Perioada">
          {PERIODS.map(([code, title]) => <button key={code} type="button" className="toggle" aria-pressed={preset === code} onClick={() => setPreset(code)}>{title}</button>)}
        </div>
        <label className="row">De la<DateInput value={from} onChange={(e) => setPeriod([e.target.value, to])} /></label>
        <label className="row">până la<DateInput value={to} onChange={(e) => setPeriod([from, e.target.value])} /></label>
        {(clients || docType) && (
          <div className="journal-partner">
            <Picker
              label="Partener" value={partner} placeholder={clients ? "Alege partenerul: sold și contracte" : "Toți partenerii"} disabled={Boolean(partnerId)}
              emptyLabel="Toți partenerii" onChange={(value) => { setPartner(value ?? ""); setContract(""); }}
              options={partnerOptions}
            />
          </div>
        )}
        {clients && partner && contracts.length > 0 && (
          <select aria-label="Contract" value={contract} onChange={(e) => setContract(e.target.value)}>
            <option value="">Toate contractele</option>
            {contracts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        )}
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută nr., partener, text" value={text} onChange={(e) => setText(e.target.value)} />
        <button type="button" className="toggle" aria-pressed={showMore} aria-expanded={showMore} onClick={() => setMoreFilters(!showMore)}
          title="Firmă, depozit, vânzător, produs sau serie, filtrele salvate">
          Filtre{extraFilters ? ` (${extraFilters})` : ""}
        </button>
        <button type="button" className="toggle" aria-pressed={showPreview} onClick={() => setShowPreview(!showPreview)}>Previzualizare</button>
        <button type="button" className="icon-button" onClick={reload} title="Actualizează lista" aria-label="Actualizează lista"><RefreshCw size={16} aria-hidden="true" /></button>
      </div>
      {showMore && (
        <div className="tools journal-more" aria-label="Mai multe filtre">
        {refs.companies.length > 1 && (
          <select aria-label="Firmă" value={company} onChange={(e) => setCompany(e.target.value)}>
            <option value="">Toate firmele</option>
            {refs.companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        )}
        {!clients && !docType && (
          <select aria-label="Depozit" value={warehouse} onChange={(e) => setWarehouse(e.target.value)}>
            <option value="">Toate depozitele</option>
            {realWarehouses(refs.warehouses).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
        )}
        {sellers.length > 1 && (
          <select aria-label="Vânzător" value={seller} onChange={(e) => setSeller(e.target.value)}>
            <option value="">Toți vânzătorii</option>
            {sellers.map(([id, title]) => <option key={id} value={id}>{title}</option>)}
          </select>
        )}
        <input type="search" className="item-search" aria-label="Caută produs sau serie" placeholder="Produs sau serie" value={item} onChange={(e) => setItem(e.target.value)} />
        <button type="button" aria-haspopup="menu" onClick={filterMenu} title="Filtrele tale salvate">Filtre salvate ▾</button>
        </div>
      )}
      {naming !== null && (
        <form className="row-form" onSubmit={saveFilter}>
          <label>Numele filtrului<input autoFocus maxLength={40} placeholder="Facturi neplătite luna aceasta" value={naming} onChange={(e) => setNaming(e.target.value)} /></label>
          <button className="primary" disabled={!naming.trim()}>Salvează filtrul</button>
          <button type="button" onClick={() => setNaming(null)}>Renunță</button>
        </form>
      )}
      <div className="journal-filters">
        {tabs && (
          <nav className="doc-tabs journal-tabs" aria-label="Tipuri de documente">
            {tabs.map(([code, title]) => (
              <button key={code} type="button" className={current[0] === code ? "active" : ""} onClick={() => { setTab(code); list.clear(); }}>{title}</button>
            ))}
          </nav>
        )}
        <div className="toggles" role="group" aria-label="Stare">
          {STATES.filter(([code]) => code === "" || counts[code] > 0 || state === code).map(([code, title]) => (
            <button key={code} type="button" className="toggle" aria-pressed={state === code} onClick={() => { setState(code); list.clear(); }}>{title} ({counts[code]})</button>
          ))}
        </div>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="list-split">
        <div className="scroll fill row-list" {...list.area}>
          <table>
            <thead>
              <tr>
                <th></th>
                <SortHeader name="type_title" sort={table.sort} onSort={table.toggle}>Document</SortHeader>
                <SortHeader name="number" sort={table.sort} onSort={table.toggle}>Nr.</SortHeader>
                <SortHeader name="date" sort={table.sort} onSort={table.toggle}>Data</SortHeader>
                <th>Ora</th>
                <SortHeader name="partner_name" sort={table.sort} onSort={table.toggle}>Partener</SortHeader>
                {withContract && <SortHeader name="contract_name" sort={table.sort} onSort={table.toggle}>Contract</SortHeader>}
                <SortHeader name="total" sort={table.sort} onSort={table.toggle} className="num">Sumă</SortHeader>
                <th>Descriere</th>
                <SortHeader name="stage_label" sort={table.sort} onSort={table.toggle}>Stare</SortHeader>
                <th className="more-cell" />
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} aria-selected={list.picked.has(row.id)} {...list.row(row, fresh.has(row.id) ? "fresh" : "")}>
                  <td className={`icon ${row.status}`} title={STATUS[row.status]}>{STATUS_ICON[row.status]}</td>
                  <td className="journal-type" title={row.type_title}>{row.type_title}{row.source && <span className="linked" title="Făcut din alt document">↩</span>}</td>
                  <td><Mark text={row.number || "—"} find={text} /></td><td>{day(row.date)}</td>
                  <td className="muted">{docTime(row)}</td><td className="journal-partner-cell" title={row.partner_name}><Mark text={row.partner_name} find={text} /></td>
                  {withContract && <td>{row.contract_name ? <>{row.contract_name}{row.contract_kind === "cash" && <span className="tag tiny">numerar</span>}</> : ""}</td>}
                  <td className="num" title={foreignNote(row)}>{Number(row.total) ? money(row.total) : "—"}{foreignNote(row) && <small className="muted rate-note">{row.currency}</small>}</td>
                  <td className="journal-note" title={row.note}><Mark text={row.note} find={text} /></td>
                  <td className="journal-state">
                    <span className={`doc-stage s-${row.stage?.code ?? row.status}`} title={row.stage?.waiting || undefined}>{row.stage_label}</span>
                    {row.paid && <span className="tag tiny">plătit</span>}
                    {row.is_auto && <span className="tag tiny" title="Făcut automat de DM, din alt document">auto</span>}
                  </td>
                  {list.more(row, `${row.type_title} ${row.number || ""}`)}
                </tr>
              ))}
              {!rows.length && (
                <tr><td colSpan={withContract ? 11 : 10} className="muted empty-row">
                  {live.length ? "Niciun document în această stare." : "Nu există documente în această perioadă."}
                  {fresher && <> <button type="button" className="link" onClick={fresher}>{type.new_title}</button></>}
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
        {showPreview && one && <DocPreview key={one.id} row={one} title={one.type_title} onOpen={() => refs.openDocument(one.doc_type, one.id)} />}
      </div>
      <footer className="totals">
        <span>{rows.length} documente</span>
        {groups.length === 1 && <span>Total {money(total)}</span>}
        {groups.length > 1 && groups.slice(0, 4).map((group) => <span key={group.code} className="type-total" title={`${group.count} documente`}>{group.title} <b>{money(group.total)}</b></span>)}
        {clients && !partner && <span className="muted">Alege un partener ca să vezi soldul lui la început și la sfârșit și contractele.</span>}
        {clients && partner && balance?.opening !== undefined && (
          <span title="Pozitiv: clientul ne datorează. Negativ: noi îi datorăm.">
            Sold la {day(from)}: <b>{money(balance.opening)}</b> · la {day(to)}: <b>{money(balance.closing)}</b>
          </span>
        )}
        {foot.length > 0 ? (
          <div className="selection-bar" role="toolbar" aria-label="Acțiuni pe ce ai ales">
            <span className="selection-name">{chosenDocs.length > 1 ? `${chosenDocs.length} alese` : `${typeTitle(chosenDocs[0].doc_type)} ${chosenDocs[0].number || "ciornă"}`}</span>
            {foot.map((entry) => (
              <button key={entry.label} type="button" className={entry.danger ? "link danger" : "link"} title={entry.keys} onClick={entry.onSelect}>{entry.label}</button>
            ))}
          </div>
        ) : <span className="muted keys-hint">{list.hint}</span>}
      </footer>
      {undo.toast}
      {list.menu}
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </section>
  );
}
