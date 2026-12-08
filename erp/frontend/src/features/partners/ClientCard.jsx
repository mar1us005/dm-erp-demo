import React, { useState } from "react";
import { ContextMenu } from "../../components/ContextMenu.jsx";
import { confirmAction } from "../../components/Confirm.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { Journal } from "../documents/Journal.jsx";
import { PartnerContracts } from "../reconcile/PartnerContracts.jsx";
import { Statement } from "../reports/Statement.jsx";
import { cardTiles } from "./clients.js";
import { shownDate } from "../../lib/dateText.js";

const KINDS = [["call", "Apel"], ["meeting", "Întâlnire"], ["message", "Mesaj"], ["note", "Notă"]];
const kindLabel = (code) => KINDS.find(([key]) => key === code)?.[1] ?? code;
const when = (value) => new Date(value).toLocaleString("ro-MD", { dateStyle: "short", timeStyle: "short" });
/* Documentele care pornesc direct din pagina partenerului, cu el completat. Factura e butonul principal. */
const LINKS = [["offer", "Ofertă"], ["proforma", "Cont de plată"], ["reservation", "Rezervare"], ["cash_in", "Încasare"], ["receipt", "Intrare marfă"], ["cash_out", "Plată"]];
const TABS = [["summary", "Rezumat"], ["documents", "Documente"], ["statement", "Decontări"], ["contracts", "Contracte"]];

/**
 * Pagina partenerului: tot ce tine de un client sau furnizor intr-un singur loc.
 * Rezumatul arata banii si comunicarea; celelalte file sunt jurnalul lui, fisa de decontari si contractele.
 */
export function ClientCard({ partnerId }) {
  const refs = useRefs();
  const [tab, setTab] = useState("summary");
  const [menu, setMenu] = useState(null);
  const [version, setVersion] = useState(0);
  const [note, setNote] = useState({ kind: "call", text: "" });
  const [contact, setContact] = useState(null);
  const [error, setError] = useState("");
  const { rows: card, error: loadError } = useList(`/api/partners/${partnerId}/card/`, version + refs.version);
  const attempt = async (work) => {
    try {
      setError("");
      await work();
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e.message);
    }
  };
  const addNote = (event) => {
    event.preventDefault();
    attempt(async () => {
      await request(`/api/partners/${partnerId}/notes/`, { method: "POST", body: note });
      setNote({ ...note, text: "" });
    });
  };
  const saveContact = (event) => {
    event.preventDefault();
    attempt(async () => {
      await request(`/api/partners/${partnerId}/contacts/`, { method: "POST", body: contact });
      setContact(null);
    });
  };
  const removeContact = async (id) => {
    if (await confirmAction({ title: "Ștergi persoana de contact?", message: "Se șterge definitiv din pagina partenerului.", confirm: "Șterge", danger: true })) {
      attempt(() => request(`/api/partners/${partnerId}/contacts/${id}/`, { method: "DELETE" }));
    }
  };
  if (!card?.id) return <section className="content full">{(loadError || error) && <p className="error">{loadError || error}</p>}</section>;

  const allowed = (code) => refs.me?.documents?.includes(code);
  const others = LINKS.filter(([code]) => allowed(code)).map(([code, label]) => ({ label, onSelect: () => refs.openDocument(code, null, { partner: partnerId }) }));
  const openMenu = (event) => {
    const box = event.currentTarget.getBoundingClientRect();
    setMenu({ x: box.left, y: box.bottom + 4, items: others });
  };
  const contactLine = [card.fiscal_code || "fără cod fiscal", card.phone, card.email].filter(Boolean).join(" · ");

  return (
    <section className="content full client-card">
      {(error || loadError) && <p className="error" role="alert">{error || loadError}</p>}
      <div className="tools">
        {allowed("invoice") && <button type="button" className="primary" onClick={() => refs.openDocument("invoice", null, { partner: partnerId })}>Factură nouă</button>}
        {others.length > 0 && <button type="button" className="menu-button" aria-haspopup="menu" onClick={openMenu}>Alt document</button>}
        <nav className="doc-tabs" aria-label="Pagina partenerului">
          {TABS.map(([code, title]) => <button key={code} type="button" className={tab === code ? "active" : ""} onClick={() => setTab(code)}>{title}</button>)}
        </nav>
        <span className="muted client-line" title={card.address || ""}>{contactLine}</span>
      </div>

      {tab === "summary" && (
        <>
          <div className="alert-cards">
            {cardTiles(card, money).map((tile) => (
              <div key={tile.label} className={`alert-card ${tile.tone ?? ""}`}>
                <span>{tile.label}</span><strong>{tile.value}</strong>{tile.note && <span className="muted">{tile.note}</span>}
              </div>
            ))}
          </div>
          <div className="client-grid">
            <section className="panel">
              <h3>Note de comunicare</h3>
              <form className="note-form" onSubmit={addNote}>
                <select aria-label="Tipul notei" value={note.kind} onChange={(e) => setNote({ ...note, kind: e.target.value })}>
                  {KINDS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                </select>
                <textarea aria-label="Nota" rows="2" placeholder="Ce s-a discutat, ce urmează" value={note.text} onChange={(e) => setNote({ ...note, text: e.target.value })} required />
                <button className="primary">Adaugă</button>
              </form>
              <ul className="timeline">
                {card.notes.map((item) => (
                  <li key={item.id}>
                    <span className="state info">{kindLabel(item.kind)}</span>
                    <p>{item.text}</p>
                    <span className="muted">{when(item.created_at)} · {item.author || "—"}</span>
                  </li>
                ))}
                {!card.notes.length && <li className="muted">Nicio notă încă.</li>}
              </ul>
            </section>
            <section className="panel">
              <h3>Persoane de contact <button type="button" className="link" onClick={() => setContact({ name: "", role: "", phone: "", email: "" })}>+ Adaugă</button></h3>
              {contact && (
                <form className="grid" onSubmit={saveContact}>
                  <label>Nume<input data-autofocus value={contact.name} onChange={(e) => setContact({ ...contact, name: e.target.value })} required /></label>
                  <label>Funcție<input value={contact.role} onChange={(e) => setContact({ ...contact, role: e.target.value })} /></label>
                  <label>Telefon<input value={contact.phone} onChange={(e) => setContact({ ...contact, phone: e.target.value })} /></label>
                  <label>E-mail<input type="email" value={contact.email} onChange={(e) => setContact({ ...contact, email: e.target.value })} /></label>
                  <button className="primary">Salvează</button>
                  <button type="button" onClick={() => setContact(null)}>Anulează</button>
                </form>
              )}
              <ul className="contacts">
                {card.contacts.map((item) => (
                  <li key={item.id}>
                    <strong>{item.name}</strong>{item.role && <span className="muted"> · {item.role}</span>}
                    <span>{[item.phone, item.email].filter(Boolean).join(" · ")}</span>
                    <button type="button" className="link" onClick={() => removeContact(item.id)}>Șterge</button>
                  </li>
                ))}
                {!card.contacts.length && !contact && <li className="muted">Nicio persoană de contact.</li>}
              </ul>
              <h3>Ultimele documente <button type="button" className="link" onClick={() => setTab("documents")}>Toate</button></h3>
              <div className="scroll">
                <table>
                  <thead><tr><th>Document</th><th>Nr.</th><th>Data</th><th className="num">Sumă</th><th>Stare</th></tr></thead>
                  <tbody>
                    {card.documents.slice(0, 12).map((doc) => (
                      <tr key={doc.id} onDoubleClick={() => refs.openDocument(doc.doc_type, doc.id)}>
                        <td>{refs.types.find((t) => t.code === doc.doc_type)?.title ?? doc.doc_type}</td>
                        <td>{doc.number || "ciornă"}</td>
                        <td>{shownDate(doc.date)}</td>
                        <td className="num">{money(doc.total)}</td>
                        <td>{doc.status === "draft" ? "Ciornă" : doc.paid ? "Plătit" : "Înregistrat"}</td>
                      </tr>
                    ))}
                    {!card.documents.length && <tr><td colSpan="5" className="muted">Niciun document.</td></tr>}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </>
      )}
      {tab === "documents" && <div className="client-tab"><Journal mode="clients" partnerId={partnerId} /></div>}
      {tab === "statement" && <div className="client-tab"><Statement subject="partners" partnerId={partnerId} /></div>}
      {tab === "contracts" && <div className="client-tab panel"><PartnerContracts partnerId={partnerId} /></div>}
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </section>
  );
}
