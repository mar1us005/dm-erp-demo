import React, { useEffect, useMemo, useRef, useState } from "react";
import { ContextMenu } from "../../components/ContextMenu.jsx";
import { Dialog } from "../../components/Dialog.jsx";
import { ItemDialog } from "../catalog/ItemDialog.jsx";
import { NO_GROUP, Tree } from "../../components/Tree.jsx";
import { useList } from "../../hooks/useList.js";
import { money } from "../../lib/format.js";
import { request } from "../../lib/api.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { addToBasket, groupWithChildren, lineSums, searchRows } from "./lines.js";
import { marks } from "../../lib/search.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { sortRows } from "../../lib/sort.js";

const SHOWN = 300;
const qty = (value) => (value == null || value === "" ? "" : Number(value).toLocaleString("ro-MD", { maximumFractionDigits: 3 }));

/* Randurile grupei alese (cu subgrupele ei) care se potrivesc cu textul cautat, cele mai potrivite primele.
   extra: pretul si stocul, ca „sub 3000” si „in stoc” sa filtreze. */
function useRows(items, groups, group, text, fields, extra) {
  return useMemo(() => {
    const inside = group == null || group === NO_GROUP ? null : groupWithChildren(groups, group);
    const scoped = group === NO_GROUP ? items.filter((item) => item.group == null) : inside ? items.filter((item) => inside.has(item.group)) : items;
    return searchRows(scoped, text, fields, extra);
  }, [items, groups, group, text, fields, extra]);
}

/* Produsele folosite de curand pe acest calculator: la fereastra deschisa fara cautare vin primele. */
const RECENT_KEY = "dm-recent-products";
const recentProducts = () => {
  try { const ids = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]"); return Array.isArray(ids) ? ids : []; } catch { return []; }
};
const rememberProducts = (ids) => {
  try { localStorage.setItem(RECENT_KEY, JSON.stringify([...new Set([...ids, ...recentProducts()])].slice(0, 40))); } catch { /* fara memorie locala */ }
};

/* Textul cu literele gasite evidentiate. */
const Marked = ({ text, query }) => (query ? marks(text, query).map((part, i) => (part.hit ? <mark key={i}>{part.text}</mark> : <React.Fragment key={i}>{part.text}</React.Fragment>)) : text);

/* Lista din dreapta: sagetile muta randul, Enter si dublu clic aleg. */
function useCursor(rows, onChoose, { onNew, onEdit } = {}) {
  const [current, setCurrent] = useState(0);
  const body = useRef(null);
  const at = Math.min(current, Math.max(rows.length - 1, 0));
  useEffect(() => { body.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" }); }, [at]);
  const onKey = (event) => {
    // Tastele unei ferestre deschise deasupra (fisa, grupa) nu misca lista de dedesubt.
    if (event.target.closest(".dialog") !== event.currentTarget.closest(".dialog")) return;
    const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 10, PageUp: -10 }[event.key];
    if (step) { event.preventDefault(); setCurrent(Math.max(0, Math.min(at + step, rows.length - 1))); }
    else if (event.key === "Insert" && onNew) { event.preventDefault(); onNew(); }
    else if (event.key === "F2" && onEdit && rows[at]) { event.preventDefault(); onEdit(rows[at]); }
    else if (event.key === "Enter" && !event.ctrlKey && event.target.tagName !== "BUTTON" && !event.target.closest(".basket")) {
      event.preventDefault();
      event.stopPropagation();
      if (rows[at]) onChoose(rows[at]);
    }
  };
  return { at, setCurrent, body, onKey };
}

/**
 * Arborele de grupe al unei ferestre de alegere, cu aceleasi actiuni ca in nomenclator pe clic dreapta:
 * grupa noua, subgrupa, redenumire, stergere (doar daca e goala).
 */
function GroupTree({ url, groups, reload, selected, onSelect, rootTitle, storageKey, withOneC = false }) {
  const [menu, setMenu] = useState(null);
  const [form, setForm] = useState(null);
  const [error, setError] = useState("");
  const openMenu = (event, target) => {
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY, items: [
      { label: target ? "Subgrupă nouă" : "Grupă nouă", onSelect: () => { setError(""); setForm({ name: "", parent: target?.id ?? null, in_1c: Boolean(target?.in_1c) }); } },
      ...(target ? [
        { label: "Redenumește grupa", onSelect: () => { setError(""); setForm({ id: target.id, name: target.name }); } },
        { label: "Șterge grupa", danger: true, onSelect: async () => {
          if (!(await confirmAction({ title: "Ștergi grupa?", message: `„${target.name}” se șterge definitiv. Merge doar dacă grupa e goală.`, confirm: "Șterge grupa", danger: true }))) return;
          try {
            await request(`${url}${target.id}/`, { method: "DELETE" });
            if (selected === target.id) onSelect(null);
            reload();
          } catch (e) {
            await confirmAction({ title: "Grupa nu s-a șters", message: e.message, confirm: "Am înțeles", cancel: "Închide" });
          }
        } },
      ] : []),
    ] });
  };
  const save = async (event) => {
    event.preventDefault();
    event.stopPropagation();
    try {
      const body = form.id ? { name: form.name } : { name: form.name, parent: form.parent, ...(withOneC ? { in_1c: form.in_1c } : {}) };
      const saved = await request(form.id ? `${url}${form.id}/` : url, { method: form.id ? "PATCH" : "POST", body });
      setForm(null);
      reload();
      if (!form.id) onSelect(saved.id);
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <aside onContextMenu={(e) => { if (!e.defaultPrevented) openMenu(e, null); }}>
      <Tree groups={groups} selected={selected} onSelect={onSelect} rootTitle={rootTitle} storageKey={storageKey} onContextMenu={openMenu} />
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {form && (
        <Dialog
          title={form.id ? "Redenumește grupa" : form.parent ? "Subgrupă nouă" : "Grupă nouă"} size="small" onClose={() => setForm(null)}
          footer={<><button type="button" onClick={() => setForm(null)}>Anulează</button><button className="primary" form="pick-group-form">Salvează</button></>}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <form id="pick-group-form" onSubmit={save}>
            <label>Denumirea grupei<input data-autofocus value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required maxLength={100} /></label>
          </form>
        </Dialog>
      )}
    </aside>
  );
}

const PARTNER_FIELDS = ["code", "name", "fiscal_code"];

/** Alegerea agentului din nomenclator, ca in TN: grupele in stanga, lista cu coloane in dreapta, cautare in toate coloanele. */
export function PartnerDialog({ partners, value, title = "Alege agentul", onPick, onClose, onChanged }) {
  const groupList = useList("/api/partner-groups/");
  const groups = groupList.rows;
  const [group, setGroup] = useState(null);
  const [text, setText] = useState("");
  const [item, setItem] = useState(null);
  const [menu, setMenu] = useState(null);
  const inGroup = group == null || group === NO_GROUP ? null : group;
  const active = useMemo(() => partners.filter((p) => !p.disabled || String(p.id) === String(value)), [partners, value]);
  const counted = useMemo(() => groups.map((g) => ({ ...g, count: active.filter((p) => p.group === g.id).length })), [groups, active]);
  const rows = useRows(active, groups, group, text, PARTNER_FIELDS);
  const shown = rows.slice(0, SHOWN);
  const cursor = useCursor(shown, (row) => onPick(row.id), { onNew: () => setItem({}), onEdit: (row) => setItem({ row }) });
  const openMenu = (event, row, index) => {
    event.preventDefault();
    if (row) cursor.setCurrent(index);
    setMenu({ x: event.clientX, y: event.clientY, items: [
      ...(row ? [{ label: "Alege", keys: "Enter", onSelect: () => onPick(row.id) }, "-"] : []),
      { label: "Agent nou", keys: "Ins", onSelect: () => setItem({}) },
      ...(row ? [{ label: "Modifică", keys: "F2", onSelect: () => setItem({ row }) }] : []),
    ] });
  };
  return (
    <>
    <Dialog
      title={title} subtitle={`${rows.length} din ${active.length} agenți${rows.length > SHOWN ? ` · se arată primii ${SHOWN}, restul prin căutare` : ""}`} size="nomenclator" onClose={onClose}
      footer={(
        <>
          <span className="spacer" />
          <button type="button" onClick={onClose}>Anulează</button>
          <button type="button" className="primary" disabled={!shown[cursor.at]} onClick={() => onPick(shown[cursor.at].id)}>Alege</button>
        </>
      )}
    >
      <div className="pick-body" onKeyDown={cursor.onKey}>
        <GroupTree url="/api/partner-groups/" groups={counted} reload={groupList.reload} selected={group} onSelect={setGroup} rootTitle="Toți agenții" storageKey="dm-pick-partners" />
        <div className="pick-list">
          <input data-autofocus type="search" aria-label="Caută agentul" placeholder="Caută după denumire sau cod fiscal" value={text} onChange={(e) => { setText(e.target.value); cursor.setCurrent(0); }} />
          <div className="scroll" ref={cursor.body} onContextMenu={(e) => openMenu(e, null)}>
            <table>
              <colgroup><col /><col className="w-mid" /><col className="w-num" /></colgroup>
              <thead><tr><th>Denumire</th><th>Cod fiscal</th><th className="num">Sold</th></tr></thead>
              <tbody>
                {shown.map((p, index) => (
                  <tr key={p.id} aria-selected={index === cursor.at} className={index === cursor.at ? "picked" : ""} onClick={() => cursor.setCurrent(index)} onDoubleClick={() => onPick(p.id)} onContextMenu={(e) => { e.stopPropagation(); openMenu(e, p, index); }}>
                    <td className="name" title={p.name}>{p.name}</td><td>{p.fiscal_code ?? ""}</td>
                    <td className="num">{p.balance == null ? "" : money(p.balance)}</td>
                  </tr>
                ))}
                {!shown.length && <tr><td colSpan="3" className="muted">Niciun agent pentru această căutare.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </Dialog>
    {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    {item && (
      <ItemDialog
        kind="partners" row={item.row ?? null} group={inGroup} others={partners} onClose={() => setItem(null)}
        onSaved={(saved) => { const fresh = !item.row; setItem(null); onChanged?.(); if (fresh) onPick(saved.id); }}
      />
    )}
    </>
  );
}

const PRODUCT_FIELDS = ["code", "name", "barcode"];

/**
 * Nomenclatorul de produse pentru document, ca in TN: grupele in stanga, lista in dreapta, cosul jos.
 * Dublu clic sau Enter pune produsul in cos (inca o data = cantitatea creste); „Adaugă în document” trece cosul in randuri.
 * single = se alege un singur produs, pentru schimbarea produsului de pe un rand.
 */
/* find: textul cu care porneste cautarea, de exemplu denumirea articolului dintr-o factura primita. */
export function ProductDialog({ products, single = false, buying = false, priceOf, quote = false, seesCost = false, onAdd, onClose, onChanged, find = "" }) {
  const groupList = useList("/api/product-groups/");
  const groups = groupList.rows;
  const [version, setVersion] = useState(0);
  // Stocul, costul mediu si ultima intrare: vin separat, lista de baza nu le are.
  const [show, setShow] = useRemembered("pickProducts", "show", { cost: false, onec: false });
  const [sort, setSort] = useState({ key: "", dir: "asc" });
  const extra = useList(`/api/products/?stock=1${show.onec ? "&onec=1" : ""}`, version).rows;
  const [item, setItem] = useState(null);
  const [menu, setMenu] = useState(null);
  const facts = useMemo(() => new Map(extra.map((p) => [p.id, p])), [extra]);
  const [group, setGroup] = useState(null);
  const [text, setText] = useState(find);
  const [basket, setBasket] = useState([]);
  const active = useMemo(() => products.filter((p) => !p.disabled), [products]);
  const counted = useMemo(() => groups.map((g) => ({ ...g, count: active.filter((p) => p.group === g.id).length })), [groups, active]);
  const byId = useMemo(() => new Map(active.map((p) => [p.id, p])), [active]);
  const searchExtra = useMemo(() => ({ priceOf: (p) => p.sale_price, stockOf: (p) => facts.get(p.id)?.stock }), [facts]);
  const found = useRows(active, groups, group, text, PRODUCT_FIELDS, searchExtra);
  // Fara cautare si fara grupa, produsele folosite de curand vin primele.
  const recent = useMemo(() => recentProducts(), []);
  const ordered = useMemo(() => {
    if (text.trim() || group != null || !recent.length) return found;
    const rank = new Map(recent.map((id, i) => [id, i]));
    return [...found].sort((a, b) => (rank.get(a.id) ?? 1e9) - (rank.get(b.id) ?? 1e9));
  }, [found, text, group, recent]);
  // Piata: cel mai mic concurent pentru produsele de pe ecran (la vanzare).
  const [market, setMarket] = useState({});
  const pick = (p, key) => {
    const fact = facts.get(p.id);
    if (key === "stock") return fact ? Number(fact.stock) : null;
    if (key === "cost") return fact?.avg_cost == null ? null : Number(fact.avg_cost);
    if (key === "onec") return fact?.onec_qty == null ? null : Number(fact.onec_qty);
    if (key === "market") return market[String(p.id)]?.market == null ? null : Number(market[String(p.id)].market);
    if (key === "sale_price") return Number(p.sale_price) || null;
    if (key === "last_in") return fact?.last_in_price == null ? null : Number(fact.last_in_price);
    return p[key];
  };
  const rows = useMemo(() => sortRows(ordered, sort.key, sort.dir, pick), [ordered, sort, facts, market]);
  const shown = rows.slice(0, SHOWN);
  const shownIds = buying ? "" : shown.map((p) => p.id).join(",");
  useEffect(() => {
    if (!shownIds) return undefined;
    const timer = setTimeout(() => {
      request(`/api/competitors/quote/?products=${shownIds}`).then((data) => setMarket((known) => ({ ...known, ...data.prices }))).catch(() => { /* fara piata coloana ramane goala */ });
    }, 250);
    return () => clearTimeout(timer);
  }, [shownIds]);
  const sortBy = (key) => setSort((now) => (now.key === key ? { key, dir: now.dir === "asc" ? "desc" : "asc" } : { key, dir: key === "code" || key === "name" ? "asc" : "desc" }));
  const head = (key, title, className = "", hint = "") => (
    <th className={`${className} sortable`} title={hint || `Ordonează după ${title}`} onClick={() => sortBy(key)} aria-sort={sort.key === key ? (sort.dir === "desc" ? "descending" : "ascending") : undefined}>
      {title}{sort.key === key ? (sort.dir === "desc" ? " ▼" : " ▲") : ""}
    </th>
  );
  const startPrice = (product) => {
    // Pe oferta si pe cont pretul porneste din piata, ca pe randul din document.
    const suggested = quote ? market[String(product.id)]?.price : null;
    if (suggested) return String(Number(suggested));
    if (priceOf) return priceOf(product);
    const last = facts.get(product.id)?.last_in_price;
    return last == null ? "0" : String(Number(last));
  };
  const accountOf = (id) => facts.get(id)?.last_in_account ?? "";
  const choose = (product) => {
    if (single) { rememberProducts([product.id]); onAdd([{ product: product.id, qty: "1", price: startPrice(product), account: accountOf(product.id) }]); return; }
    setBasket((items) => addToBasket(items, product, startPrice(product)));
  };
  const cursor = useCursor(shown, choose, { onNew: () => setItem({}), onEdit: (row) => setItem({ row }) });
  const setLine = (index, patch) => setBasket(basket.map((line, i) => (i === index ? { ...line, ...patch } : line)));
  const inGroup = group == null || group === NO_GROUP ? null : group;
  const openMenu = (event, row, index) => {
    event.preventDefault();
    if (row) cursor.setCurrent(index);
    setMenu({ x: event.clientX, y: event.clientY, items: [
      ...(row ? [{ label: single ? "Alege" : "Pune în coș", keys: "Enter", onSelect: () => choose(row) }, "-"] : []),
      { label: "Produs nou", keys: "Ins", onSelect: () => setItem({}) },
      ...(row ? [{ label: "Modifică", keys: "F2", onSelect: () => setItem({ row }) }] : []),
      ...(!single && basket.length ? ["-", { label: "Golește coșul", danger: true, onSelect: () => setBasket([]) }] : []),
    ] });
  };
  const total = basket.reduce((sum, item) => sum + lineSums(item).gross, 0);
  const confirm = () => {
    rememberProducts(basket.map((item) => item.product));
    onAdd(basket.filter((item) => Number(item.qty) > 0).map((item) => ({ ...item, account: accountOf(item.product) })));
  };
  return (
    <>
    <Dialog
      title={single ? "Alege produsul" : "Adaugă produse"} subtitle={`${rows.length} din ${active.length} produse${rows.length > SHOWN ? ` · se arată primele ${SHOWN}, restul prin grupă sau căutare` : ""}`} size="nomenclator" onClose={onClose} dirty={basket.length > 0}
      footer={single ? <button type="button" onClick={onClose}>Anulează</button> : (
        <>
          <span className="spacer" />
          <button type="button" onClick={onClose}>Anulează</button>
          <button type="button" className="primary" disabled={!basket.length} onClick={confirm}>Adaugă în document{basket.length ? ` (${basket.length})` : ""}</button>
        </>
      )}
    >
      <div className="pick-body" onKeyDown={(event) => { if (event.key === "Enter" && event.ctrlKey && basket.length && event.target.closest(".dialog") === event.currentTarget.closest(".dialog")) { event.preventDefault(); event.stopPropagation(); confirm(); } else cursor.onKey(event); }}>
        <GroupTree url="/api/product-groups/" groups={counted} reload={groupList.reload} selected={group} onSelect={setGroup} rootTitle="Toate produsele" storageKey="dm-pick-products" withOneC />
        <div className="pick-list">
          <div className="pick-search">
            <input data-autofocus type="search" aria-label="Caută produsul" placeholder="Cod, denumire sau cod de bare · „sub 3000”, „în stoc”" value={text} onChange={(e) => { setText(e.target.value); cursor.setCurrent(0); }} />
            {seesCost && <button type="button" className="toggle" aria-pressed={Boolean(show.cost)} onClick={() => setShow({ ...show, cost: !show.cost })} title="Costul mediu al fiecărui produs">Cost</button>}
            <button type="button" className="toggle" aria-pressed={Boolean(show.onec)} onClick={() => setShow({ ...show, onec: !show.onec })} title="Stocul din contabilitatea 1C">1C</button>
          </div>
          <div className="scroll" ref={cursor.body} onContextMenu={(e) => openMenu(e, null)}>
            <table>
              <colgroup><col className="w-code" /><col /><col className="w-unit" /><col className="w-unit" />{show.onec && <col className="w-unit" />}{show.cost && seesCost && <col className="w-num" />}<col className="w-num" />{buying && <col className="w-num" />}{!buying && <col className="w-num" />}</colgroup>
              <thead>
                <tr>
                  {head("code", "Cod")}{head("name", "Denumire")}<th>UM</th>{head("stock", "Stoc", "num", "Stocul din DM, în toate depozitele")}
                  {show.onec && head("onec", "1C", "num", "Stocul din 1C")}
                  {show.cost && seesCost && head("cost", "Cost", "num", "Costul mediu, cu TVA")}
                  {buying ? head("last_in", "Ultima intrare", "num", "Cu TVA inclus") : head("sale_price", "Preț vânzare", "num", "Prețul din fișă, cu TVA")}
                  {buying && head("sale_price", "Preț vânzare", "num")}
                  {!buying && head("market", "Piață", "num", "Cel mai mic preț la concurenți (întâi cei cu stoc)")}
                </tr>
              </thead>
              <tbody>
                {shown.map((p, index) => {
                  const fact = facts.get(p.id);
                  return (
                    <tr key={p.id} aria-selected={index === cursor.at} className={index === cursor.at ? "picked" : ""} onClick={() => cursor.setCurrent(index)} onDoubleClick={() => choose(p)} onContextMenu={(e) => { e.stopPropagation(); openMenu(e, p, index); }}>
                      <td className="code"><Marked text={p.code} query={text} /></td><td className="name" title={p.name}><Marked text={p.name} query={text} /></td><td>{p.unit}</td>
                      <td className="num">{fact ? qty(fact.stock) : ""}</td>
                      {show.onec && <td className="num">{fact?.onec_qty == null ? "—" : qty(fact.onec_qty)}</td>}
                      {show.cost && seesCost && <td className="num">{fact?.avg_cost == null ? "—" : money(fact.avg_cost)}</td>}
                      {buying && <td className="num">{fact?.last_in_price == null ? "—" : money(fact.last_in_price)}</td>}
                      <td className="num">{Number(p.sale_price) ? money(p.sale_price) : "—"}</td>
                      {!buying && <td className="num market" title={market[String(p.id)] ? `${market[String(p.id)].site_title}${market[String(p.id)].in_stock ? "" : ", fără stoc"}` : ""}>{market[String(p.id)] ? money(market[String(p.id)].market) : "—"}</td>}
                    </tr>
                  );
                })}
                {!shown.length && <tr><td colSpan={9} className="muted">Niciun produs pentru această căutare.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
        {!single && (
          <div className="basket">
            <table>
              <colgroup><col className="w-code" /><col /><col className="w-num" /><col className="w-num" /><col className="w-num" /><col className="w-x" /></colgroup>
              <thead><tr><th>Cod</th><th>Denumire</th><th className="num">Cantitate</th><th className="num" title="Cu TVA inclus">Preț</th><th className="num">Total</th><th></th></tr></thead>
              <tbody>
                {basket.map((item, index) => {
                  const product = byId.get(item.product);
                  return (
                    <tr key={item.product}>
                      <td className="code">{product?.code}</td><td className="name" title={product?.name}>{product?.name}</td>
                      <td><input aria-label="Cantitate" type="number" min="0.001" step="0.001" value={item.qty} onChange={(e) => setLine(index, { qty: e.target.value })} /></td>
                      <td><input aria-label="Preț" type="number" min="0" step="0.0001" value={item.price} onChange={(e) => setLine(index, { price: e.target.value })} /></td>
                      <td className="num">{money(lineSums(item).gross)}</td>
                      <td><button type="button" className="remove" title="Scoate din coș" aria-label="Scoate din coș" onClick={() => setBasket(basket.filter((_, i) => i !== index))}>×</button></td>
                    </tr>
                  );
                })}
                {!basket.length && <tr><td colSpan="6" className="muted">Coșul e gol. Enter sau dublu clic pune produsul în coș; Ctrl+Enter îl trece în document.</td></tr>}
              </tbody>
              {basket.length > 0 && <tfoot><tr><td colSpan="4">{basket.length} {basket.length === 1 ? "produs" : "produse"}</td><td className="num"><b>{money(total)}</b></td><td></td></tr></tfoot>}
            </table>
          </div>
        )}
      </div>
    </Dialog>
    {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    {item && (
      <ItemDialog
        kind="products" row={item.row ?? null} group={inGroup} onClose={() => setItem(null)}
        onSaved={(saved) => { const fresh = !item.row; setItem(null); setVersion((v) => v + 1); onChanged?.(); if (fresh) setText(saved.code ?? ""); }}
      />
    )}
    </>
  );
}
