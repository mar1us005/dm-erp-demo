import { Mark, useRowList, useUndo } from "../../components/RowList.jsx";
import { useRemembered } from "../../lib/listPrefs.js";
import { SortHeader } from "../../components/SortHeader.jsx";
import { useSorted } from "../../lib/sort.js";
import React, { useState } from "react";
import { confirmAction } from "../../components/Confirm.jsx";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";

export const CURRENCIES = [["MDL", "Lei"], ["USD", "USD"], ["EUR", "EUR"]];
const BLANK = { name: "", kind: "cash", currencies: ["MDL"], iban: "", bank_name: "", is_default: false, allow_negative: false };

/** Valutele pastrate cand se schimba tipul: contul bancar are una singura, casa poate avea mai multe. */
export function currenciesFor(kind, currencies) {
  const list = (currencies?.length ? currencies : ["MDL"]).filter((c) => CURRENCIES.some(([code]) => code === c));
  return kind === "bank" ? [list[0] ?? "MDL"] : list.length ? list : ["MDL"];
}

/** Soldul pe fiecare valuta, scris pe scurt: „12.300,00 MDL · 450,00 USD”. */
export function balanceText(account) {
  const balances = account.balances ?? (account.balance != null ? { MDL: account.balance } : {});
  return Object.entries(balances).map(([currency, value]) => `${money(value)} ${currency}`).join(" · ") || "—";
}

/** Conturile bancare (o valuta) si casele de numerar (una sau mai multe valute).
    La incasarea sau plata in valuta, DM ia cursul BNM al zilei. Articolele sunt in ecranul lor (treasury/Categories.jsx). */
export function MoneySetup() {
  const refs = useRefs();
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState("");
  const attempt = async (work) => {
    try {
      setError("");
      await work();
      refs.bump();
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    }
  };
  const saveAccount = async (event) => {
    event.preventDefault();
    const { id, name, kind, iban, bank_name: bankName, is_default: isDefault, allow_negative: allowNegative } = editing;
    const body = {
      name: name.trim(), kind, currencies: currenciesFor(kind, editing.currencies), iban: kind === "bank" ? iban.replace(/\s/g, "").toUpperCase() : "",
      bank_name: kind === "bank" ? bankName.trim() : "", is_default: isDefault, allow_negative: allowNegative,
    };
    const before = refs.moneyAccounts.find((a) => a.id === id);
    if (before && (before.iban !== body.iban || before.name !== body.name) && !(await confirmAction({
      title: "Salvezi modificările contului?",
      message: before.iban !== body.iban ? `IBAN-ul „${before.iban || "—"}” devine „${body.iban || "—"}”. Apare pe conturile de plată de acum înainte.` : `„${before.name}” devine „${body.name}”.`,
      confirm: "Salvează",
    }))) return;
    const ok = await attempt(() => request(id ? `/api/money-accounts/${id}/` : "/api/money-accounts/", {
      method: id ? "PATCH" : "POST", body: { ...body, company: before?.company ?? refs.companies[0]?.id },
    }));
    if (ok) setEditing(null);
    if (ok && id) list.select(id);
  };
  const toggleCurrency = (code) => {
    const has = editing.currencies.includes(code);
    const next = has ? editing.currencies.filter((c) => c !== code) : [...editing.currencies, code];
    setEditing({ ...editing, currencies: next.length ? next : editing.currencies });
  };
  const set = (field) => (e) => setEditing({ ...editing, [field]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const [text, setText] = useRemembered("money", "search", "");
  const undo = useUndo();
  const live = refs.moneyAccounts.filter((a) => !undo.hidden.has(a.id));
  const needle = text.trim().toLowerCase();
  const shown = needle ? live.filter((a) => `${a.name} ${a.bank_name ?? ""} ${a.iban ?? ""}`.toLowerCase().includes(needle)) : live;
  const table = useSorted(shown, "", undefined, "money");
  const remove = (group) => {
    list.clear();
    undo.later(group, () => attempt(async () => { for (const a of group) await request(`/api/money-accounts/${a.id}/`, { method: "DELETE" }); }),
      group.length === 1 ? `„${group[0].name}” a fost șters.` : `${group.length} conturi au fost șterse.`);
  };
  const start = (account) => { setError(""); setEditing(account ? { ...BLANK, ...account, currencies: currenciesFor(account.kind, account.currencies) } : { ...BLANK }); };
  const list = useRowList({
    rows: table.rows,
    name: "money",
    title: "Conturi și case",
    newLabel: "Cont sau casă nouă",
    remove,
    canRemove: (a) => !a.bank_ref && !Object.values(a.balances ?? { MDL: a.balance ?? 0 }).some((value) => Number(value)),
    open: start,
    create: () => start(null),
    copy: (a) => start({ ...a, id: undefined, name: `${a.name} (copie)`, iban: "", is_default: false }),
    extra: (a, group) => (group.length > 1 ? [] : [
      { label: "Fă-l implicit pentru plăți", disabled: a.is_default, onSelect: () => attempt(() => request(`/api/money-accounts/${a.id}/`, { method: "PATCH", body: { is_default: true } })) },
      { label: "Fișă cont", onSelect: () => refs.actions.accountCard() },
    ]),
  });

  return (
    <section className="content full" onKeyDown={list.keys}>
      <div className="tools">
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută cont, bancă sau IBAN" value={text} onChange={(e) => setText(e.target.value)} />
        <button type="button" className="primary" title="Insert" onClick={() => start(null)}>Cont sau casă nouă</button>
      </div>
      {error && !editing && <p className="error" role="alert">{error}</p>}
      {list.bar}
      <div className="scroll fill row-list" {...list.area}>
        <table>
          <thead>
            <tr>
              <SortHeader name="name" sort={table.sort} onSort={table.toggle}>Denumire</SortHeader>
              <SortHeader name="kind" sort={table.sort} onSort={table.toggle}>Tip</SortHeader>
              <th>Valute</th>
              <SortHeader name="bank_name" sort={table.sort} onSort={table.toggle}>Banca · IBAN</SortHeader>
              <SortHeader name="is_default" sort={table.sort} onSort={table.toggle}>Implicit</SortHeader>
              <SortHeader name="balance" sort={table.sort} onSort={table.toggle} className="num">Sold</SortHeader>
              <th className="more-cell" />
            </tr>
          </thead>
          <tbody>
            {table.rows.map((a) => (
              <tr key={a.id} {...list.row(a)}>
                <td><strong><Mark text={a.name} find={text} /></strong></td>
                <td>{a.kind === "bank" ? <span className="tag sync">bancă</span> : <span className="tag ok">casă</span>}</td>
                <td>{currenciesFor(a.kind, a.currencies).join(", ")}</td>
                <td>{a.kind === "bank" ? [a.bank_name, a.iban].filter(Boolean).join(" · ") || "—" : <span className="muted">—</span>}</td>
                <td>{a.is_default ? "pentru plăți" : "—"}</td>
                <td className="num">{balanceText(a)}</td>
                {list.more(a, a.name)}
              </tr>
            ))}
            {!table.rows.length && <tr><td colSpan={7} className="muted">{needle ? "Nimic pentru căutarea aceasta." : "Niciun cont."}</td></tr>}
          </tbody>
        </table>
      </div>
      <footer className="totals"><span>{table.rows.length} conturi și case</span><span className="muted keys-hint">{list.hint}</span></footer>
      {undo.toast}
      {list.menu}

      {editing && (
        <Dialog
          title={editing.id ? editing.name : "Cont sau casă nouă"}
          size="small"
          onClose={() => setEditing(null)}
          footer={<><button type="button" onClick={() => setEditing(null)}>Anulează</button><button className="primary" form="account-form" disabled={!editing.name.trim()}>Salvează</button></>}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <form id="account-form" className="grid" onSubmit={saveAccount}>
            <label className="wide">Denumire<input data-autofocus value={editing.name} maxLength={100} onChange={set("name")} required placeholder="Casa principală, MAIB lei, MAIB USD…" /></label>
            <label className="wide">Tip
              <select value={editing.kind} disabled={Boolean(editing.id)} onChange={(e) => setEditing({ ...editing, kind: e.target.value, currencies: currenciesFor(e.target.value, editing.currencies) })}>
                <option value="cash">Casă (numerar)</option><option value="bank">Cont bancar</option>
              </select>
            </label>
            {editing.kind === "bank" ? (
              <>
                <label className="wide">Valuta contului
                  <select value={editing.currencies[0]} onChange={(e) => setEditing({ ...editing, currencies: [e.target.value] })}>
                    {CURRENCIES.map(([code, title]) => <option key={code} value={code}>{title}</option>)}
                  </select>
                </label>
                <label className="wide">Banca<input value={editing.bank_name} maxLength={100} onChange={set("bank_name")} placeholder="MAIB, Victoriabank…" /></label>
                <label className="wide">IBAN<input value={editing.iban} maxLength={34} onChange={set("iban")} /></label>
              </>
            ) : (
              <div className="wide field-block">
                <span className="field-title">Valutele casei</span>
                <div className="chips" role="group" aria-label="Valutele casei">
                  {CURRENCIES.map(([code, title]) => (
                    <button key={code} type="button" className={editing.currencies.includes(code) ? "chip on" : "chip"} onClick={() => toggleCurrency(code)}>{title}</button>
                  ))}
                </div>
              </div>
            )}
            <label className="check wide"><input type="checkbox" checked={editing.is_default} onChange={set("is_default")} />Implicit pentru plăți (factura marcată plătită)</label>
            <label className="check wide"><input type="checkbox" checked={editing.allow_negative} onChange={set("allow_negative")} />Permite sold negativ</label>
          </form>
        </Dialog>
      )}
    </section>
  );
}
