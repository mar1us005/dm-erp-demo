import { TwinNote } from "../../components/TwinNote.jsx";
import { twins } from "../../lib/twins.js";
import { useRefs } from "../../state/refs.js";
import React, { useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { BankPicker } from "../partners/BankPicker.jsx";
import { fullCode, sameCode } from "../partners/clients.js";
import { PartnerContracts } from "../reconcile/PartnerContracts.jsx";
import { groupPaths } from "../documents/lines.js";

export const BLANK_PARTNER = {
  kind: "organization", name: "", fiscal_code: "", vat_code: "", address: "", postal_address: "", city: "", phone: "", email: "",
  non_resident: false, credit_limit: "", accounts: [],
};

const KINDS = [["organization", "Organizație"], ["person", "Persoană fizică"]];
const BLANK_ACCOUNT = { name: "", account: "", account2: "", bank: null, main: false };

/* IDNP (persoana fizica) are 13 cifre si incepe cu 2; restul sunt organizatii. */
export const kindFromCode = (code) => (/^2\d{12}$/.test(code ?? "") ? "person" : "organization");

/* Contul nou primeste numele ca in 1C: „Denumire 1”, „Denumire 2”... */
export const nextAccountName = (partnerName, accounts) => `${(partnerName || "Cont").slice(0, 46)} ${accounts.length + 1}`;

/* Un singur cont principal; primul cont adaugat devine principal. */
export function makeMain(accounts, index) {
  return accounts.map((account, i) => ({ ...account, main: i === index }));
}

/**
 * Fisa agentului. Fila Generale e asezata ca fisa produsului (cod, tip, denumire, apoi restul pe doua coloane);
 * fila Conturi bancare e ca in 1C: lista, butoanele in dreapta ei si contul principal dedesubt; fila Contracte
 * arata contractele agentului, care porneste cu Banca si Cash.
 */
export function PartnerFields({ form, setForm, setError, code1c, partnerId, others = [], onOpenExisting }) {
  const groups = useList("/api/partner-groups/").rows;
  const isNew = !partnerId;
  const allPartners = useRefs()?.partners ?? [];
  // Alt partener are deja acest cod fiscal: se deschide el, nu se face o dublura.
  const twin = sameCode(others, form.fiscal_code, partnerId);
  const [tab, setTab] = useState("general");
  const grids = useList("/api/price-lists/").rows;
  const banks = useList("/api/banks/").rows;
  const [editing, setEditing] = useState(null);
  // Contul ales in lista, ca in 1C: pe el lucreaza Modifică, Șterge si Fă principal.
  const [picked, setPicked] = useState(null);
  const accounts = form.accounts ?? [];
  const chosenAccount = picked != null ? accounts[picked] ?? null : null;
  const set = (field) => (e) => setForm({ ...form, [field]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const checkTaxpayer = async (code = form.fiscal_code, base = form) => {
    try {
      const info = await request(`/api/efactura/taxpayer/?code=${encodeURIComponent(code)}`);
      setForm({ ...base, fiscal_code: code, name: info.name || base.name, address: base.address || info.address, vat_code: base.vat_code || info.vat_code });
      setError(info.is_actor ? "" : "Partenerul nu folosește e-Factura.");
    } catch (e) {
      setError(e.message);
    }
  };
  const setCode = (e) => {
    const code = e.target.value;
    // Tipul urmeaza codul fiscal cat timp nu a fost ales de mana.
    const next = { ...form, fiscal_code: code, kind: form.kindTouched ? form.kind : kindFromCode(code) };
    setForm(next);
    // Agent nou, cod complet si inca fara nume: datele vin singure de la SFS.
    if (isNew && fullCode(code) && !form.name.trim() && !sameCode(others, code, partnerId)) checkTaxpayer(code.trim(), next);
  };

  const startAccount = (index) => {
    const account = index == null ? { ...BLANK_ACCOUNT, name: nextAccountName(form.name, accounts) } : { ...accounts[index] };
    setEditing({ index, account });
  };
  const suggestBank = async (number) => {
    if (editing.account.bank || number.replace(/\s/g, "").length < 6) return;
    try {
      const bank = await request(`/api/banks/suggest/?account=${encodeURIComponent(number)}`);
      if (bank?.id) setEditing((e) => (e && !e.account.bank ? { ...e, account: { ...e.account, bank: bank.id } } : e));
    } catch {
      /* Propunerea e doar un ajutor. */
    }
  };
  const saveAccount = () => {
    const account = { ...editing.account, account: editing.account.account.replace(/\s/g, "").toUpperCase() };
    let next = editing.index == null ? [...accounts, account] : accounts.map((a, i) => (i === editing.index ? account : a));
    if (!next.some((a) => a.main)) next = makeMain(next, 0);
    setForm({ ...form, accounts: next });
    setEditing(null);
  };
  const removeAccount = (index) => {
    let next = accounts.filter((_, i) => i !== index);
    if (next.length && !next.some((a) => a.main)) next = makeMain(next, 0);
    setForm({ ...form, accounts: next });
  };
  const bankName = (id) => banks.find((b) => b.id === id)?.name ?? "";
  const main = accounts.find((a) => a.main);

  return (
    <>
      <nav className="doc-tabs wide partner-tabs" aria-label="File partener">
        <button type="button" className={tab === "general" ? "active" : ""} onClick={() => setTab("general")}>Generale</button>
        <button type="button" className={tab === "accounts" ? "active" : ""} onClick={() => setTab("accounts")}>
          Conturi bancare{accounts.length ? ` (${accounts.length})` : ""}
        </button>
        <button type="button" className={tab === "contracts" ? "active" : ""} onClick={() => setTab("contracts")}>Contracte</button>
      </nav>

      <label>Cod<input value={code1c || ""} readOnly placeholder="automat, din 1C" tabIndex={-1} title="Codul îl dă 1C la prima trimitere" /></label>
      <label>Tip
        <select value={form.kind ?? "organization"} onChange={(e) => setForm({ ...form, kind: e.target.value, kindTouched: true })}>
          {KINDS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>
      <label className="wide">Denumire<input data-autofocus value={form.name} onChange={set("name")} required maxLength={100} /></label>
      <TwinNote rows={twins(form.name, allPartners, (row) => row.id === partnerId)} what="un agent" />
      <label className="wide">Grupă
        <select value={form.group ?? ""} onChange={(e) => setForm({ ...form, group: e.target.value === "" ? null : Number(e.target.value) })}>
          <option value="">Fără grupă</option>
          {groupPaths(groups).map((group) => <option key={group.id} value={group.id}>{group.label}</option>)}
        </select>
      </label>
      {twin && (
        <p className="wide notice" role="status">
          Codul fiscal îl are deja „{twin.name}”.{" "}
          {onOpenExisting && <button type="button" className="link" onClick={() => onOpenExisting(twin)}>Deschide-l pe acela</button>}
        </p>
      )}

      {tab === "contracts" ? (
        partnerId
          ? <PartnerContracts partnerId={partnerId} />
          : <p className="wide muted">La salvare agentul primește două contracte, Bancă și Cash. Altele, și în alte valute, le adaugi aici după salvare.</p>
      ) : tab === "general" ? (
        <>
          <label>Cod fiscal<input value={form.fiscal_code} onChange={setCode} maxLength={20} /></label>
          <label>Cod TVA<input value={form.vat_code} onChange={set("vat_code")} maxLength={12} /></label>
          {form.fiscal_code && <button type="button" onClick={() => checkTaxpayer()} title="Aduce denumirea, adresa și codul TVA de la SFS">Completează de la SFS</button>}
          <label className="wide">Adresă juridică<input value={form.address ?? ""} onChange={set("address")} maxLength={85} /></label>
          <label className="wide">Adresă poștală<input value={form.postal_address ?? ""} onChange={set("postal_address")} maxLength={85} /></label>
          <label>Oraș<input value={form.city ?? ""} onChange={set("city")} maxLength={30} /></label>
          <label>Telefoane<input value={form.phone ?? ""} onChange={set("phone")} maxLength={50} /></label>
          <label>E-mail<input type="email" value={form.email ?? ""} onChange={set("email")} /></label>
          <div className="wide field-row">
            <label>Grila de preț
              <select value={form.price_list ?? ""} onChange={(e) => setForm({ ...form, price_list: e.target.value ? Number(e.target.value) : null })}>
                <option value="">Retail (implicit)</option>
                {grids.filter((g) => !g.is_default).map((g) => <option key={g.id} value={g.id}>{g.name}{Number(g.discount) ? ` (−${Number(g.discount)}%)` : ""}</option>)}
              </select>
            </label>
            <label>Limită de credit<input type="number" step="0.01" min="0" placeholder="fără limită" value={form.credit_limit ?? ""} onChange={set("credit_limit")} /></label>
            <label className="switch">
              <input type="checkbox" role="switch" checked={Boolean(form.non_resident)} onChange={set("non_resident")} />
              <span className="track" aria-hidden="true"><span className="thumb" /></span>
              <span>Nerezident</span>
            </label>
          </div>
        </>
      ) : (
        <div className="wide accounts-box">
          <div className="accounts-1c">
            <div className="accounts-list" role="listbox" aria-label="Conturi bancare">
              {accounts.map((account, index) => (
                <div
                  key={account.id ?? `new-${index}`}
                  role="option"
                  tabIndex={0}
                  aria-selected={picked === index}
                  className={[account.main && "main", picked === index && "picked", "account"].filter(Boolean).join(" ")}
                  onClick={() => setPicked(index)}
                  onDoubleClick={() => startAccount(index)}
                >
                  <span className="account-name">{account.name}</span>
                  <span className="account-number">{account.account}</span>
                  <span className="muted">{bankName(account.bank) || account.bank_name || "fără bancă"}</span>
                </div>
              ))}
              {!accounts.length && <p className="muted">Niciun cont bancar.</p>}
            </div>
            <div className="accounts-buttons">
              <button type="button" onClick={() => startAccount(null)}>Adaugă</button>
              {chosenAccount && <button type="button" onClick={() => startAccount(picked)}>Modifică</button>}
              {chosenAccount && <button type="button" onClick={() => { removeAccount(picked); setPicked(null); }}>Șterge</button>}
            </div>
          </div>
          <div className="accounts-main">
            <span className="muted">Principal:</span>
            <span className="account-main-name">{main ? `${main.name}, ${main.account}` : "—"}</span>
            {chosenAccount && !chosenAccount.main && <button type="button" onClick={() => setForm({ ...form, accounts: makeMain(accounts, picked) })}>Fă principal</button>}
          </div>
          {editing ? (
            <div
              className="grid account-form"
              onKeyDown={(e) => {
                // Enter pastreaza contul, nu salveaza tot partenerul.
                if (e.key === "Enter" && e.target.tagName === "INPUT") { e.preventDefault(); if (editing.account.account.trim()) saveAccount(); }
              }}
            >
              <label className="wide">Denumire cont<input data-autofocus value={editing.account.name} maxLength={50} onChange={(e) => setEditing({ ...editing, account: { ...editing.account, name: e.target.value } })} /></label>
              <label className="wide">Cont (IBAN)
                <input
                  value={editing.account.account} maxLength={34}
                  onChange={(e) => setEditing({ ...editing, account: { ...editing.account, account: e.target.value } })}
                  onBlur={(e) => suggestBank(e.target.value)}
                />
              </label>
              <label>Cont 2<input value={editing.account.account2 ?? ""} maxLength={30} onChange={(e) => setEditing({ ...editing, account: { ...editing.account, account2: e.target.value } })} /></label>
              <div className="wide field-block">
                <span className="field-title">Banca</span>
                <BankPicker
                  banks={banks} value={editing.account.bank ?? null} account={editing.account.account}
                  onChange={(id) => setEditing({ ...editing, account: { ...editing.account, bank: id } })}
                />
              </div>
              <button type="button" className="primary" disabled={!editing.account.account.trim()} onClick={saveAccount}>{editing.index == null ? "Adaugă contul" : "Păstrează"}</button>
              <button type="button" onClick={() => setEditing(null)}>Anulează</button>
            </div>
          ) : null}
          {!banks.length && <p className="muted">Lista băncilor vine din 1C la prima sincronizare.</p>}
        </div>
      )}
    </>
  );
}
