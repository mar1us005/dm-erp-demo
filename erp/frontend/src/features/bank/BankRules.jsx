import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { Picker } from "../../components/Picker.jsx";
import { confirmAction } from "../../components/Confirm.jsx";
import { InlineText, Mark, useRowList, useUndo } from "../../components/RowList.jsx";
import { neighbours } from "../../lib/rowList.js";
import { SortHeader } from "../../components/SortHeader.jsx";
import { useRemembered } from "../../lib/listPrefs.js";
import { useSorted } from "../../lib/sort.js";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { shownDate } from "../../lib/dateText.js";

const DIRECTIONS = [["", "Oricare"], ["in", "Intrare"], ["out", "Ieșire"]];
const SOURCES = { dm: "DM", "1c": "din 1C", learned: "învățată" };
const EMPTY = {
  name: "", active: true, order: 500, direction: "", account: null, words: "", fiscal_code: "", iban: "", partner: null, with_partner: false,
  amount_min: "", amount_max: "", corr_account: "", sub_kind: "", sub_code: "", sub2_kind: "", sub2_code: "", cashflow_code: "",
  category: null, set_partner: null, contract: null, transfer: false,
};

export function conditions(rule, names = {}) {
  const parts = [];
  if (rule.direction) parts.push(rule.direction === "in" ? "intrare" : "ieșire");
  if (rule.account) parts.push(names.account?.(rule.account) ?? "un cont");
  if (rule.words) parts.push(`„${rule.words.replaceAll("&", " și ").replaceAll("|", " sau ")}”`);
  if (rule.fiscal_code) parts.push(`cod fiscal ${rule.fiscal_code}`);
  if (rule.iban) parts.push(`IBAN ${rule.iban}`);
  if (rule.partner) parts.push(names.partner?.(rule.partner) ?? "partener");
  if (rule.with_partner) parts.push("cu partener");
  if (rule.amount_min) parts.push(`≥ ${money(rule.amount_min)}`);
  if (rule.amount_max) parts.push(`≤ ${money(rule.amount_max)}`);
  return parts.join(" · ") || "orice rând";
}

export function results(rule, names = {}) {
  const parts = [];
  if (rule.transfer) parts.push("transfer propriu");
  if (rule.corr_account) parts.push(`cont ${rule.corr_account}`);
  if (rule.sub_kind) parts.push(`${rule.sub_kind} ${rule.sub_code}`);
  if (rule.sub2_kind) parts.push(`${rule.sub2_kind} ${rule.sub2_code}`);
  if (rule.cashflow_code) parts.push(`flux ${rule.cashflow_code}`);
  if (rule.category) parts.push(names.category?.(rule.category) ?? "articol");
  if (rule.set_partner) parts.push(`partener ${names.partner?.(rule.set_partner) ?? ""}`.trim());
  return parts.join(" · ") || "—";
}

function RuleForm({ rule, onClose, onSaved }) {
  const refs = useRefs();
  const [form, setForm] = useState({ ...EMPTY, ...rule });
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event?.target ? (event.target.type === "checkbox" ? event.target.checked : event.target.value) : event }));
  const partnerOptions = useMemo(() => refs.partners.map((p) => ({ value: p.id, label: p.name, hint: p.fiscal_code })), [refs.partners]);
  const banks = refs.moneyAccounts.filter((a) => a.kind === "bank");
  const body = { ...form, amount_min: form.amount_min || null, amount_max: form.amount_max || null };
  const tryIt = async () => {
    try {
      setError("");
      setPreview(await request("/api/bank/rules/preview/", { method: "POST", body }));
    } catch (e) {
      setError(e.message);
    }
  };
  const save = async (event) => {
    event?.preventDefault();
    try {
      const saved = await request(rule.id ? `/api/bank/rules/${rule.id}/` : "/api/bank/rules/", { method: rule.id ? "PATCH" : "POST", body });
      onSaved(saved);
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <Dialog
      title={rule.id ? "Regulă contabilă" : "Regulă nouă"} size="bank-rule" onClose={onClose} dirty
      footer={(
        <>
          <button type="button" onClick={tryIt}>Încearcă</button>
          <span className="spacer" />
          <button type="button" onClick={onClose}>Anulează</button>
          <button type="button" className="primary" onClick={save}>Salvează</button>
        </>
      )}
    >
      {error && <p className="error" role="alert">{error}</p>}
      <form onSubmit={save} className="rule-form">
        <div className="grid">
          <label className="wide">Nume<input value={form.name} onChange={set("name")} /></label>
          <label>Ordinea<input type="number" value={form.order} onChange={set("order")} /></label>
          <label className="check"><input type="checkbox" checked={form.active} onChange={set("active")} />Activă</label>
        </div>
        <h3>Când</h3>
        <div className="grid">
          <label>Sensul
            <select value={form.direction} onChange={set("direction")}>{DIRECTIONS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
          </label>
          <label>Contul
            <select value={form.account ?? ""} onChange={(e) => set("account")(e.target.value || null)}>
              <option value="">Oricare</option>
              {banks.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
          </label>
          <label className="wide">Textul din destinație<input value={form.words} onChange={set("words")} placeholder="chirie|arenda  sau  p102&tva" /></label>
          <label>Cod fiscal<input value={form.fiscal_code} onChange={set("fiscal_code")} /></label>
          <label>IBAN contrapartidă<input value={form.iban} onChange={set("iban")} /></label>
          <label className="wide">Partenerul<Picker label="Partener" value={form.partner ?? ""} placeholder="Oricare" emptyLabel="Oricare" options={partnerOptions} onChange={(v) => set("partner")(v || null)} /></label>
          <label>Suma de la<input type="number" step="0.01" value={form.amount_min ?? ""} onChange={set("amount_min")} /></label>
          <label>până la<input type="number" step="0.01" value={form.amount_max ?? ""} onChange={set("amount_max")} /></label>
          <label className="check wide"><input type="checkbox" checked={form.with_partner} onChange={set("with_partner")} />Doar dacă rândul are partener</label>
        </div>
        <h3>Atunci</h3>
        <div className="grid">
          <label>Cont 1C<input list="bank-accounts-1c" value={form.corr_account} onChange={set("corr_account")} placeholder="221.1" /></label>
          <label>Subconto<input value={form.sub_kind} onChange={set("sub_kind")} placeholder="Затраты" /></label>
          <label>Cod<input value={form.sub_code} onChange={set("sub_code")} placeholder="12/10" /></label>
          <label>Subconto 2<input value={form.sub2_kind} onChange={set("sub2_kind")} placeholder="ВидыДеятельности" /></label>
          <label>Cod 2<input value={form.sub2_code} onChange={set("sub2_code")} /></label>
          <label>Flux de numerar<input value={form.cashflow_code} onChange={set("cashflow_code")} placeholder="1/2" /></label>
          <label>Articol DM
            <select value={form.category ?? ""} onChange={(e) => set("category")(e.target.value || null)}>
              <option value="">—</option>
              {refs.categories.map((c) => <option key={c.id} value={c.id}>{c.name}{c.kind === "income" ? " (venit)" : ""}</option>)}
            </select>
          </label>
          <label className="wide">Pune partenerul<Picker label="Pune partenerul" value={form.set_partner ?? ""} placeholder="—" emptyLabel="—" options={partnerOptions} onChange={(v) => set("set_partner")(v || null)} /></label>
          <label className="check wide"><input type="checkbox" checked={form.transfer} onChange={set("transfer")} />Transfer între conturile proprii</label>
        </div>
      </form>
      {preview && (
        <div className="rule-preview">
          <h3>Ar prinde {preview.count} rânduri din ultimele 120 de zile</h3>
          {preview.lines.map((l) => (
            <div key={l.id} className="sync-row"><span className="muted">{shownDate(l.date)}</span> {money(l.amount)} · {l.counterparty} · {l.purpose} <span className="muted">{l.corr_account}</span></div>
          ))}
        </div>
      )}
    </Dialog>
  );
}

/* Regulile contabile ale extraselor: de sus în jos, fiecare completează doar ce a rămas gol. */
export function BankRules() {
  const refs = useRefs();
  const company = refs.companies[0]?.id;
  const [rules, setRules] = useState([]);
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => setRules(await request("/api/bank/rules/")), []);
  useEffect(() => { load().catch((e) => setError(e.message)); }, [load]);
  const names = {
    account: (id) => refs.moneyAccounts.find((a) => a.id === id)?.name,
    partner: (id) => refs.partners.find((p) => p.id === id)?.name,
    category: (id) => refs.categories.find((c) => c.id === id)?.name,
  };
  const toggle = async (rule) => {
    try {
      await request(`/api/bank/rules/${rule.id}/`, { method: "PATCH", body: { active: !rule.active } });
      await load();
    } catch (e) {
      setError(e.message);
    }
  };
  const undo = useUndo();
  const [inline, setInline] = useState(null);
  const remove = (group) => {
    list.clear();
    undo.later(group, async () => {
      try {
        for (const rule of group) await request(`/api/bank/rules/${rule.id}/`, { method: "DELETE" });
      } catch (e) {
        setError(e.message);
      }
      await load();
    }, group.length === 1 ? `Regula „${group[0].name || group[0].when}” a fost ștearsă.` : `${group.length} reguli au fost șterse.`);
  };
  const setFields = async (changes) => {
    try {
      for (const { id, ...body } of changes) await request(`/api/bank/rules/${id}/`, { method: "PATCH", body });
    } catch (e) {
      setError(e.message);
    }
    await load();
  };
  const byOrder = [...rules].sort((a, b) => a.order - b.order || a.id - b.id);
  const [text, setText] = useRemembered("bankRules", "search", "");
  const [only, setOnly] = useRemembered("bankRules", "only", "all");
  const needle = text.trim().toLowerCase();
  const shown = rules
    .filter((rule) => !undo.hidden.has(rule.id))
    .filter((rule) => only === "all" || (only === "active") === rule.active)
    .map((rule) => ({ ...rule, when: conditions(rule, names), then: results(rule, names) }))
    .filter((rule) => !needle || `${rule.name} ${rule.when} ${rule.then}`.toLowerCase().includes(needle));
  const table = useSorted(shown, "order", undefined, "bankRules");
  const switchAll = async (group, active) => {
    try {
      for (const rule of group) await request(`/api/bank/rules/${rule.id}/`, { method: "PATCH", body: { active } });
    } catch (e) {
      setError(e.message);
    }
    await load();
  };
  const copyOf = (rule) => {
    const copy = { ...rules.find((item) => item.id === rule.id), name: rule.name ? `${rule.name} (copie)` : "" };
    delete copy.id;
    delete copy.source;
    return copy;
  };
  const list = useRowList({
    rows: table.rows,
    name: "bankRules",
    title: "Reguli contabile bancă",
    newLabel: "Regulă nouă",
    open: (rule) => setEditing(rules.find((item) => item.id === rule.id)),
    create: () => setEditing({}),
    copy: (rule) => setEditing(copyOf(rule)),
    remove,
    extra: (rule, group) => (group.length > 1 ? [
      { label: `Pornește ${group.length} reguli`, onSelect: () => switchAll(group, true) },
      { label: `Oprește ${group.length} reguli`, onSelect: () => switchAll(group, false) },
    ] : [
      { label: rule.active ? "Oprește regula" : "Pornește regula", onSelect: () => toggle(rule) },
      { label: "Mută mai sus", disabled: !neighbours(byOrder, rule.id, -1).length, onSelect: () => setFields(neighbours(byOrder, rule.id, -1)) },
      { label: "Mută mai jos", disabled: !neighbours(byOrder, rule.id, 1).length, onSelect: () => setFields(neighbours(byOrder, rule.id, 1)) },
    ]),
  });
  const fromOnec = async () => {
    if (!(await confirmAction({ title: "Preiei regulile din 1C?", message: "Se citesc regulile contabilului pentru maib (КБ_НастройкаОперации). Regulile aduse înainte din 1C se înlocuiesc.", confirm: "Preia" }))) return;
    setBusy(true);
    setError("");
    try {
      const { id } = await request("/api/bank/journal/onec/", { method: "POST", body: { company, action: "rules" } });
      for (let i = 0; i < 400; i += 1) {
        await new Promise((r) => { setTimeout(r, 1500); });
        const state = await request(`/api/bank/journal/onec/?company=${company}`);
        if (state.job?.id === id && state.job.state === "done") {
          setNotice(`Din 1C: ${state.job.result.read} reguli citite, ${state.job.result.rules} adăugate.`);
          break;
        }
        if (state.job?.id === id && state.job.state === "error") throw new Error(`1C: ${state.job.message}`);
      }
      await load();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  return (
    <section className="content full journal bank-rules" onKeyDown={list.keys}>
      <div className="tools">
        <div className="toggles">
          {[["all", "Toate", rules.length], ["active", "Active", rules.filter((r) => r.active).length], ["off", "Oprite", rules.filter((r) => !r.active).length]].map(([code, title, count]) => (
            <button key={code} type="button" className="toggle" aria-pressed={only === code} onClick={() => setOnly(code)}>{title} ({count})</button>
          ))}
        </div>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută regulă, condiție sau cont" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="primary" title="Insert" onClick={() => setEditing({})}>Regulă nouă</button>
        <button disabled={busy} onClick={fromOnec}>{busy ? "1C lucrează…" : "Preia din 1C"}</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {list.bar}
      <div className="scroll fill row-list" {...list.area}>
        <table>
          <thead>
            <tr>
              <SortHeader name="order" sort={table.sort} onSort={table.toggle} className="num">Ordine</SortHeader>
              <SortHeader name="active" sort={table.sort} onSort={table.toggle}>Activă</SortHeader>
              <SortHeader name="name" sort={table.sort} onSort={table.toggle}>Regula</SortHeader>
              <SortHeader name="when" sort={table.sort} onSort={table.toggle}>Când</SortHeader>
              <SortHeader name="then" sort={table.sort} onSort={table.toggle}>Atunci</SortHeader>
              <SortHeader name="source" sort={table.sort} onSort={table.toggle}>Sursa</SortHeader>
              <th className="more-cell" />
            </tr>
          </thead>
          <tbody>
            {table.rows.map((rule) => (
              <tr key={rule.id} {...list.row(rule, rule.active ? "" : "muted")}>
                <td className="num">
                  <InlineText
                    value={rule.order} type="number" label={`Ordinea regulii ${rule.name}`} editing={inline === rule.id}
                    onStart={() => setInline(rule.id)} onCancel={() => setInline(null)}
                    onSave={(order) => { setInline(null); if (order !== "") setFields([{ id: rule.id, order: Number(order) }]); }}
                  />
                </td>
                <td><input type="checkbox" aria-label="Activă" checked={rule.active} onChange={() => toggle(rule)} /></td>
                <td>{rule.name ? <Mark text={rule.name} find={text} /> : "—"}</td>
                <td><Mark text={rule.when} find={text} /></td>
                <td><Mark text={rule.then} find={text} /></td>
                <td><span className="tag tiny">{SOURCES[rule.source] ?? rule.source}</span></td>
                {list.more(rule, rule.name)}
              </tr>
            ))}
            {!table.rows.length && <tr><td colSpan={7} className="muted empty-row">{rules.length ? "Nimic pentru căutarea aceasta." : <>Nicio regulă. <button type="button" className="link" onClick={() => setEditing({})}>Regulă nouă</button></>}</td></tr>}
          </tbody>
        </table>
      </div>
      <footer className="totals"><span>{table.rows.length} reguli</span><span className="muted keys-hint">{list.hint}</span></footer>
      {undo.toast}
      {list.menu}
      {editing && <RuleForm rule={editing} onClose={() => setEditing(null)} onSaved={async (saved) => { setEditing(null); setNotice(`Salvat. ${saved.changed ? `${saved.changed} rânduri nerezolvate s-au completat după regulă.` : ""}`); await load(); }} />}
    </section>
  );
}
