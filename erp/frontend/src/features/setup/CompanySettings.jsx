import React, { useEffect, useState } from "react";
import { confirmAction } from "../../components/Confirm.jsx";
import { request } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";
import { isAdmin } from "../../layout/menus.js";

export const TABS = [
  ["general", "Generale", [["name", "Denumire", "wide"], ["short_name", "Denumire scurtă"], ["fiscal_code", "Cod fiscal"], ["vat_code", "Cod TVA"], ["address", "Adresă juridică", "wide"], ["postal_address", "Adresă poștală (dacă e alta)", "wide"]]],
  ["contacts", "Contacte", [["phone", "Telefon"], ["mobile", "Mobil"], ["email", "E-mail"], ["website", "Site"], ["contact_person", "Persoana de contact", "wide"]]],
  ["documents", "Pentru documente", [["director", "Director"], ["accountant", "Contabil-șef"]]],
];
const TEXT_FIELDS = TABS.flatMap(([, , fields]) => fields.map(([key, label]) => [key, label]));
const EXTRA = [["doc_footer", "Text la subsolul ofertelor și conturilor"], ["print_account", "Contul de pe conturile de plată"], ["logo", "Logo"]];
const BLANK = Object.fromEntries([...TEXT_FIELDS, ...EXTRA].map(([key]) => [key, ""]));

const formOf = (company) => Object.fromEntries(Object.keys(BLANK).map((key) => [key, company?.[key] ?? ""]));

/** Ce s-a schimbat fata de datele salvate: [eticheta, inainte, dupa]. Logo-ul apare doar ca „schimbat”. */
export function changedFields(before, after) {
  return [...TEXT_FIELDS, ...EXTRA].filter(([key]) => String(after[key] ?? "").trim() !== String(before[key] ?? "")).map(([key, label]) => (
    key === "logo" ? [label, before.logo ? "imagine" : "", after.logo ? "imagine nouă" : ""] : [label, String(before[key] ?? ""), String(after[key] ?? "").trim()]
  ));
}

/** Firmele: datele de pe facturi, e-Factura, 1C si din antetul ofertelor si conturilor de plata.
    Le adauga si le schimba doar administratorul, cu confirmare. */
export function CompanySettings() {
  const refs = useRefs();
  const editable = isAdmin(refs.me);
  const [selected, setSelected] = useState(refs.companies[0]?.id ?? null);
  const [tab, setTab] = useState("general");
  const [form, setForm] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const company = selected === "new" ? null : refs.companies.find((c) => c.id === selected) ?? refs.companies[0];
  useEffect(() => { setForm(formOf(company)); }, [company?.id, selected]);
  if (!form) return <section className="content full"><p className="muted">Se încarcă…</p></section>;
  const before = formOf(company);
  const changes = changedFields(before, form);
  const banks = refs.moneyAccounts.filter((a) => a.kind === "bank" && (!company || a.company === company.id));

  const save = async (event) => {
    event.preventDefault();
    if (!changes.length || !form.name.trim()) return;
    const list = changes.map(([label, from, to]) => `${label}: „${from || "—"}” → „${to || "—"}”`).join(". ");
    if (!(await confirmAction(company
      ? { title: "Schimbi datele firmei?", message: `${list}. Apar pe documentele de acum înainte.`, confirm: "Salvează" }
      : { title: `Adaugi firma ${form.name.trim()}?`, message: "Se creează și o casă în lei, un depozit principal și depozitul virtual 1C.", confirm: "Adaugă firma" }))) return;
    try {
      setError("");
      const body = Object.fromEntries(Object.entries(form).map(([key, value]) => [key, typeof value === "string" ? value.trim() : value]));
      body.print_account = form.print_account || null;
      const saved = await request(company ? `/api/companies/${company.id}/` : "/api/companies/", { method: company ? "PATCH" : "POST", body });
      setNotice(company ? "Datele firmei au fost salvate." : "Firma a fost adăugată.");
      setSelected(saved.id);
      refs.bump();
    } catch (e) {
      setError(e.message);
    }
  };
  const pickLogo = (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    if (file.size > 300 * 1024) {
      setError("Logo-ul trebuie să aibă cel mult 300 KB.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => setForm((f) => ({ ...f, logo: String(reader.result) }));
    reader.readAsDataURL(file);
  };
  const set = (key) => (e) => { setNotice(""); setForm({ ...form, [key]: e.target.value }); };
  const fields = TABS.find(([key]) => key === tab)[2];

  return (
    <section className="split company-settings">
      <aside>
        <div className="tree" role="listbox" aria-label="Firme">
          {refs.companies.map((c) => (
            <div key={c.id} role="option" aria-selected={company?.id === c.id} className={company?.id === c.id ? "node active" : "node"} onClick={() => { setNotice(""); setError(""); setSelected(c.id); }}>
              <span className="label">{c.short_name || c.name}</span>
            </div>
          ))}
          {selected === "new" && <div className="node active"><span className="label">Firmă nouă</span></div>}
        </div>
        {/* Aplicatia lucreaza cu o singura firma: a doua nu ar avea de unde fi aleasa. */}
        {editable && selected !== "new" && refs.companies.length === 0 && <button type="button" className="link autogroup-open" onClick={() => { setNotice(""); setError(""); setSelected("new"); }}>+ Adaugă firmă</button>}
      </aside>
      <div className="content scrolling setup-page">
        <h2>Datele firmei</h2>
        <p className="muted">Apar pe facturi, pe e-Factura, în 1C și în antetul ofertelor și conturilor de plată. {editable ? "" : "Le poate schimba doar administratorul."}</p>
        {error && <p className="error" role="alert">{error}</p>}
        {notice && <p className="notice" role="status">{notice}</p>}
        <nav className="doc-tabs" aria-label="Datele firmei">
          {TABS.map(([key, title]) => <button key={key} type="button" className={tab === key ? "active" : ""} onClick={() => setTab(key)}>{title}</button>)}
        </nav>
        <form className="card grid" onSubmit={save}>
          {fields.map(([key, label, wide]) => (
            <label key={key} className={wide || ""}>{label}
              <input value={form[key]} disabled={!editable} onChange={set(key)} required={key === "name"} maxLength={key.includes("address") ? 250 : 120} />
            </label>
          ))}
          {tab === "documents" && (
            <>
              <label className="wide">Contul bancar de pe conturile de plată
                <select value={form.print_account ?? ""} disabled={!editable} onChange={(e) => setForm({ ...form, print_account: e.target.value ? Number(e.target.value) : "" })}>
                  <option value="">Primul cont bancar cu IBAN</option>
                  {banks.map((a) => <option key={a.id} value={a.id}>{a.name}{a.iban ? ` · ${a.iban}` : ""}</option>)}
                </select>
              </label>
              <label className="wide">Text la subsolul ofertelor și conturilor de plată
                <textarea rows={3} value={form.doc_footer} disabled={!editable} onChange={set("doc_footer")} placeholder="de exemplu: Oferta este valabilă 5 zile lucrătoare. Prețurile includ TVA." />
              </label>
              <div className="wide logo-field">
                <span className="field-title">Logo</span>
                {form.logo ? <img src={form.logo} alt="Logo-ul firmei" /> : <span className="muted">fără logo</span>}
                {editable && (
                  <>
                    <label className="file-button small">Alege imaginea<input type="file" accept="image/png,image/jpeg,image/svg+xml" onChange={pickLogo} /></label>
                    {form.logo && <button type="button" className="link" onClick={() => setForm({ ...form, logo: "" })}>Scoate logo-ul</button>}
                  </>
                )}
              </div>
            </>
          )}
          {editable && (
            <div className="wide setup-actions">
              <button className="primary" disabled={!changes.length || !form.name.trim()}>{company ? "Salvează" : "Adaugă firma"}</button>
              <button type="button" disabled={!changes.length} onClick={() => (company ? setForm(formOf(company)) : setSelected(refs.companies[0]?.id ?? null))}>Renunță</button>
            </div>
          )}
        </form>
      </div>
    </section>
  );
}
