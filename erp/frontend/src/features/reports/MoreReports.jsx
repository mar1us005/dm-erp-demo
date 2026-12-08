import React, { useState } from "react";
import { usePeriod, useReport } from "../../components/Report.jsx";
import { useList } from "../../hooks/useList.js";
import { canSee } from "../../layout/menus.js";
import { money } from "../../lib/format.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { useRefs } from "../../state/refs.js";
import { productActions, qty, useStockFilters } from "./StockReport.jsx";
import { dayOrDash as day } from "../../lib/dateText.js";

const matches = (row, text) => !text.trim() || `${row.product_code} ${row.product_name}`.toLowerCase().includes(text.trim().toLowerCase());

/* Miscarea stocului pe perioada: sold initial, intrari, iesiri, sold final, pe produs. */
export function StockMovement() {
  const refs = useRefs();
  const period = usePeriod("stock-movement");
  const filters = useStockFilters("stock-movement");
  const [text, setText] = useState("");
  const [moved, setMoved] = useRemembered("stock-movement", "moved", false);
  const { rows: data, error } = useList(`/api/reports/stock-movement/?date_from=${period.from}&date_to=${period.to}&${filters.params}`, refs.version);
  const rows = (data.rows ?? []).filter((row) => matches(row, text) && (!moved || Number(row.incoming) || Number(row.outgoing)));
  const number = (key, title) => ({ key, title, num: true, format: qty, total: true, value: (row) => Number(row[key]) });
  const report = useReport({
    name: "stock-movement", title: `Mișcarea stocului ${day(period.from)} – ${day(period.to)}`, rows, find: text, rowKey: (row) => row.product, sort: "product_name",
    open: (row) => refs.actions.productCard({ id: row.product, name: row.product_name }),
    extra: productActions(refs, { from: period.from, to: period.to }),
    empty: "Nicio marfă și nicio mișcare în perioada aleasă.",
    columns: [
      { key: "product_code", title: "Cod" }, { key: "product_name", title: "Produs" },
      number("opening", "Sold inițial"), number("incoming", "Intrări"), number("outgoing", "Ieșiri"), number("closing", "Sold final"),
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        {period.bar}{filters.bar}
        <button type="button" className="toggle" aria-pressed={moved} onClick={() => setMoved(!moved)}>Doar cu mișcare</button>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută cod sau produs" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {report.view}
      <footer className="totals"><span>{report.rows.length} produse</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}

const IDLE = [30, 60, 90, 180, 365];

/* Marfa fara miscare: ce are stoc si nu s-a vandut de N zile (sau deloc). */
export function DeadStock() {
  const refs = useRefs();
  const [days, setDays] = useRemembered("dead-stock", "days", 90);
  const filters = useStockFilters("dead-stock");
  const [text, setText] = useState("");
  const { rows: data, error } = useList(`/api/reports/dead-stock/?days=${days}&${filters.params}`, refs.version);
  const showsCost = canSee(refs.me, "products");
  const rows = (data.rows ?? []).filter((row) => matches(row, text));
  const report = useReport({
    name: "dead-stock", title: `Marfă fără vânzare de ${days} zile`, rows, find: text, rowKey: (row) => row.product,
    open: (row) => refs.actions.productCard({ id: row.product, name: row.product_name }),
    extra: productActions(refs, {}),
    empty: "Toată marfa din stoc s-a vândut în acest interval.",
    columns: [
      { key: "product_code", title: "Cod" }, { key: "product_name", title: "Produs" },
      { key: "qty", title: "Cantitate", num: true, format: qty, total: true, value: (row) => Number(row.qty) },
      { key: "value", title: "Valoare", num: true, total: true, hide: !showsCost, value: (row) => Number(row.value) },
      { key: "last_sale", title: "Ultima vânzare", cell: (row) => (row.last_sale ? day(row.last_sale) : <span className="muted">niciodată</span>) },
      { key: "idle_days", title: "Zile fără vânzare", num: true, format: (value) => `${value} zile`, value: (row) => row.idle_days },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        <div className="toggles" role="group" aria-label="Fără vânzare de">
          {IDLE.map((value) => <button key={value} type="button" className="toggle" aria-pressed={Number(days) === value} onClick={() => setDays(value)}>{value} zile</button>)}
        </div>
        {filters.bar}
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută cod sau produs" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {showsCost && (
        <div className="alert-cards">
          <div className="alert-card slow"><span>Bani blocați în marfa care stă</span><strong>{money(data.value ?? 0)} <small>lei</small></strong><span className="muted">{(data.rows ?? []).length} produse</span></div>
        </div>
      )}
      {report.view}
      <footer className="totals"><span>{report.rows.length} produse</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}

/* De platit: furnizorii carora le datoram. */
export function Payables() {
  const refs = useRefs();
  const [text, setText] = useState("");
  const { rows: data, error } = useList("/api/reports/payables/", refs.version);
  const all = data.rows ?? [];
  const rows = all.filter((row) => row.name.toLowerCase().includes(text.trim().toLowerCase()));
  const report = useReport({
    name: "payables", title: "De plătit", rows, find: text, rowKey: (row) => row.partner,
    open: (row) => refs.actions.clientCard({ id: row.partner, name: row.name }),
    extra: (row) => [
      { label: "Intrările de la el", onSelect: () => refs.actions.journalFor({ docType: "receipt", partner: row.partner, preset: "year", title: `Intrări: ${row.name}` }) },
      { label: "Plată nouă", onSelect: () => refs.openDocument("cash_out", null, { partner: row.partner, total: String(row.total) }) },
      { label: "Jurnalul partenerului", onSelect: () => refs.actions.partnerJournal({ id: row.partner, name: row.name }) },
    ],
    empty: all.length ? "Niciun furnizor nu se potrivește." : "Nu datorăm nimic furnizorilor.",
    columns: [
      { key: "name", title: "Furnizor" }, { key: "phone", title: "Telefon" },
      { key: "documents", title: "Intrări", num: true, format: (value) => value || "—" },
      { key: "last_receipt", title: "Ultima intrare", cell: (row) => day(row.last_receipt) },
      { key: "total", title: "De plătit", num: true, total: true, value: (row) => Number(row.total), cell: (row) => <b>{money(row.total)}</b> },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        <input type="search" aria-label="Caută" title="Ctrl+F" autoFocus placeholder="Caută furnizorul" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="alert-cards">
        <div className="alert-card"><span>De plătit în total</span><strong>{money(data.total ?? 0)} <small>lei</small></strong></div>
        <div className="alert-card"><span>Furnizori cărora le datorăm</span><strong>{all.length}</strong></div>
      </div>
      {report.view}
      <footer className="totals"><span>{report.rows.length} furnizori</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}

/* Registrul de casa pe zile: sold la inceputul zilei, incasari, plati, sold la sfarsit. */
export function CashRegister() {
  const refs = useRefs();
  const period = usePeriod("cash-register");
  const [account, setAccount] = useRemembered("cash-register", "account", "");
  const { rows: data, error } = useList(`/api/reports/cash-register/?date_from=${period.from}&date_to=${period.to}${account ? `&account=${account}` : ""}`, refs.version);
  const rows = data.rows ?? [];
  const sum = (key) => ({ key, title: { opening: "Sold la început", incoming: "Încasări", outgoing: "Plăți", closing: "Sold la sfârșit" }[key], num: true, value: (row) => Number(row[key]) });
  const report = useReport({
    name: "cash-register", title: `Registrul de casă: ${data.name ?? ""}, ${day(period.from)} – ${day(period.to)}`, rows, rowKey: (row) => row.date, sort: "date",
    open: (row) => refs.actions.journalFor({ tab: "money", from: row.date, to: row.date, title: `Casă și bancă, ${day(row.date)}` }),
    empty: "Nicio mișcare de bani în perioada aleasă.",
    columns: [
      { key: "date", title: "Ziua", cell: (row) => day(row.date) },
      sum("opening"), { ...sum("incoming"), total: true }, { ...sum("outgoing"), total: true }, sum("closing"),
      { key: "documents", title: "Documente", num: true, format: (value) => value, total: true },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        <select aria-label="Cont sau casă" value={account || data.account || ""} onChange={(e) => setAccount(e.target.value)}>
          {refs.moneyAccounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
        {period.bar}
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="alert-cards">
        <div className="alert-card"><span>Sold la {day(period.from)}</span><strong>{money(data.opening ?? 0)} <small>lei</small></strong></div>
        <div className="alert-card"><span>Sold la {day(period.to)}</span><strong>{money(data.closing ?? 0)} <small>lei</small></strong></div>
      </div>
      {report.view}
      <footer className="totals"><span>{report.rows.length} zile cu mișcări</span><span className="muted keys-hint">{report.hint}</span></footer>
      {report.menu}
    </section>
  );
}
