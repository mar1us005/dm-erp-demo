import React, { useEffect, useRef, useState } from "react";
import { request } from "../../lib/api.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { ItemDialog } from "../catalog/ItemDialog.jsx";
import { byProgress, countedText, groupText, progressText } from "./countRules.js";
import { signal, useScanFocus, when } from "./countTools.js";

const TAG = { done: "finalizat", counting: "în lucru" };

function ProductRow({ row, active, onOpen, children }) {
  return (
    <li>
      <button type="button" onClick={() => onOpen(row.product)} className={`count-row${row.status ? ` p-${row.status}` : ""}${active ? " is-active" : ""}`} aria-current={active || undefined}>
        <strong>{row.name}</strong>
        <span>{row.code}{row.status ? ` · ${countedText(row)}` : ""}{children}</span>
        {row.status && <span className={`count-tag t-${row.status}`}>{TAG[row.status]}</span>}
      </button>
    </li>
  );
}

/**
 * O inventariere deschisa, cu doua file. „Nomenclator”: produsele pe grupe si cautarea in tot nomenclatorul; de aici
 * alegi, scanezi sau adaugi un produs. „Scanate”: ce s-a numarat pana acum, cu cine si cand.
 */
export function CountSession({ session, isAdmin, wide, view, setView, version, error, activeProduct, scanHere, onBack, onOpenProduct, onError, onChanged, onOpenDocument }) {
  const [text, setText] = useState("");
  const [found, setFound] = useState(null);
  const [browse, setBrowse] = useState(null);
  const [adding, setAdding] = useState(false);
  const [keyboard, setKeyboard] = useState(false);
  const [events, setEvents] = useState(null);
  const [editing, setEditing] = useState(null);
  const box = useRef(null);
  const root = useRef(null);
  const asked = useRef(0);
  const open = session.status === "open";
  const browsing = view.tab === "browse";
  const logging = view.tab === "log" && isAdmin;
  useScanFocus(box, root, scanHere && browsing && !adding);
  // Campul de scanare e activ de la inceput si dupa intoarcerea de la un produs, fara tastatura pe ecran.
  useEffect(() => { if (scanHere && browsing && !adding) box.current?.focus({ preventScroll: true }); }, [scanHere, browsing, adding]);

  useEffect(() => {
    let current = true;
    request(`/api/counts/${session.id}/browse/${view.group ? `?group=${view.group}` : ""}`)
      .then((data) => { if (current) setBrowse(data); })
      .catch((e) => { if (current) { onError(e.message); setView((v) => ({ ...v, group: null })); } });
    return () => { current = false; };
  }, [session.id, view.group, version]);

  const run = async (value, enter) => {
    const turn = ++asked.current;
    try {
      const rows = await request(`/api/counts/${session.id}/products/?q=${encodeURIComponent(value)}`);
      if (turn !== asked.current) return;
      // Codul scanat (sau singurul produs gasit la Enter) duce direct la produs.
      if (enter && rows.length === 1 && open) { setText(""); setFound(null); onOpenProduct(rows[0].product); return; }
      setFound(rows);
      if (enter && !rows.length) signal(false);
    } catch (e) {
      onError(e.message);
    }
  };
  const search = (event) => {
    event.preventDefault();
    if (text.trim()) run(text.trim(), true);
  };
  // La scris de mana lista se filtreaza singura, dupa o scurta pauza.
  useEffect(() => {
    const value = text.trim();
    if (value.length < 2) { asked.current += 1; setFound(null); return undefined; }
    const timer = setTimeout(() => run(value, false), 350);
    return () => clearTimeout(timer);
  }, [text, version]);

  // Jurnalul se reincarca la fiecare schimbare din numaratoare, deci se vede in timp real.
  useEffect(() => {
    if (!logging) return undefined;
    let current = true;
    request(`/api/counts/${session.id}/log/`).then((rows) => { if (current) setEvents(rows); }).catch((e) => onError(e.message));
    return () => { current = false; };
  }, [logging, session.id, version, session.stamp, onError]);

  const startEdit = async () => {
    try {
      const rows = await request("/api/warehouses/");
      setEditing({ title: session.title, warehouse: session.warehouse, warehouses: rows.filter((w) => w.kind !== "onec") });
    } catch (e) {
      onError(e.message);
    }
  };
  const saveEdit = async (event) => {
    event.preventDefault();
    try {
      await request(`/api/counts/${session.id}/`, { method: "PATCH", body: { title: editing.title, warehouse: editing.warehouse } });
      setEditing(null);
      onChanged();
    } catch (e) {
      onError(e.message);
    }
  };
  const remove = async () => {
    const ask = {
      title: "Ștergi inventarierea?", confirm: "Șterge inventarierea", danger: true,
      message: `„${session.title}” se șterge cu tot ce s-a scanat: ${session.products} produse, ${session.serials} serii, comentarii, poze și jurnal. Nu se mai poate recupera.`,
    };
    if (!(await confirmAction(ask))) return;
    try {
      await request(`/api/counts/${session.id}/`, { method: "DELETE" });
      onBack();
    } catch (e) {
      onError(e.message);
    }
  };
  const admin = (path, confirm) => async () => {
    if (confirm && !(await confirmAction(confirm))) return;
    try {
      const result = await request(`/api/counts/${session.id}/${path}/`, { method: "POST" });
      if (path === "make-document") onOpenDocument?.(result.doc_type, result.document);
      onChanged();
    } catch (e) {
      onError(e.message);
    }
  };
  const go = (group) => setView({ tab: "browse", group });
  const path = browse?.path ?? [];
  const parent = path.length > 1 ? path[path.length - 2] : null;
  const counted = byProgress(session.counted ?? []);

  return (
    <section className={`count${wide ? " count-fill" : ""}`} ref={root}>
      <header className="count-head">
        <button type="button" className="back" onClick={onBack} aria-label="Înapoi la inventarieri">‹</button>
        <div><h1>{session.title}</h1><p className="muted">{session.warehouse_name} · {progressText(session)}</p></div>
      </header>
      {error && <p className="count-error" role="alert">{error}</p>}
      {!open && <p className="count-note">Numărătoarea este închisă.{session.document ? " Soldul inițial a fost creat." : ""}</p>}
      <div className="count-tabs" role="tablist">
        <button type="button" role="tab" aria-selected={browsing} onClick={() => setView({ ...view, tab: "browse" })}>Nomenclator</button>
        <button type="button" role="tab" aria-selected={view.tab === "counted"} onClick={() => setView({ ...view, tab: "counted" })}>Scanate <b>{session.products}</b></button>
        {isAdmin && <button type="button" role="tab" aria-selected={logging} onClick={() => setView({ ...view, tab: "log" })}>Jurnal</button>}
      </div>

      {browsing && (
        <>
          <form className="count-scan" onSubmit={search}>
            <input
              ref={box} aria-label="Caută sau scanează produsul" placeholder="Scanează codul sau scrie denumirea" value={text}
              onChange={(e) => setText(e.target.value)} inputMode={keyboard ? "search" : "none"} enterKeyHint="search" autoComplete="off"
              onPointerDown={() => setKeyboard(true)} onBlur={() => setKeyboard(false)}
            />
            {text && <button type="button" onClick={() => { setText(""); setFound(null); box.current?.focus(); }} aria-label="Șterge căutarea">×</button>}
          </form>
          {found ? (
            <>
              <h2>Găsite în tot nomenclatorul: {found.length}{found.length === 40 ? " (primele)" : ""}</h2>
              <ul className="count-list">
                {found.map((row) => <ProductRow key={row.product} row={row} active={row.product === activeProduct} onOpen={onOpenProduct} />)}
              </ul>
              {!found.length && <p className="muted">Niciun produs pentru „{text}”.</p>}
            </>
          ) : (
            <>
              <nav className="count-crumbs" aria-label="Grupa">
                <button type="button" onClick={() => go(null)} disabled={!path.length}>Toate</button>
                {path.map((step, index) => (
                  <React.Fragment key={step.id}>
                    <span aria-hidden="true">›</span>
                    <button type="button" onClick={() => go(step.id)} disabled={index === path.length - 1}>{step.name}</button>
                  </React.Fragment>
                ))}
              </nav>
              <div className="count-browse">
                {(path.length > 0 || browse?.groups.length > 0) && (
                  <ul className="count-groups">
                    {path.length > 0 && <li><button type="button" className="up" onClick={() => go(parent?.id ?? null)}><strong>‹ {parent?.name ?? "Toate grupele"}</strong></button></li>}
                    {browse?.groups.map((group) => (
                      <li key={group.id}>
                        <button type="button" onClick={() => go(group.id)}>
                          <strong>{group.name}</strong>
                          <span>{groupText(group)}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <ul className="count-list">
                  {browse?.products.map((row) => <ProductRow key={row.product} row={row} active={row.product === activeProduct} onOpen={onOpenProduct} />)}
                </ul>
              </div>
              {browse && !browse.groups.length && !browse.products.length && <p className="muted">Grupa nu are produse.</p>}
            </>
          )}
          {open && <button type="button" className="big" onClick={() => setAdding(true)}>+ Produs nou{path.length ? ` în ${path[path.length - 1].name}` : " în nomenclator"}</button>}
        </>
      )}

      {logging && (
        <>
          {events && !events.length && <p className="muted">Nicio operațiune încă.</p>}
          {events && events.length > 0 && (
            <table className="count-log">
              <thead><tr><th>Când</th><th>Cine</th><th>Produs</th><th>Operațiune</th></tr></thead>
              <tbody>
                {events.map((row) => (
                  <tr key={row.id}><td>{when(row.at)}</td><td>{row.by}</td><td>{row.product}</td><td>{row.text}</td></tr>
                ))}
              </tbody>
            </table>
          )}
          <div className="count-admin">
            <button type="button" className="big" onClick={startEdit}>Modifică inventarierea</button>
            <button type="button" className="big danger-text" onClick={remove}>Șterge inventarierea</button>
          </div>
          {editing && (
            <form className="count-card count-sheet" onSubmit={saveEdit}>
              <strong>Modifică inventarierea</strong>
              <label>Denumirea<input autoFocus value={editing.title} maxLength={120} onChange={(e) => setEditing({ ...editing, title: e.target.value })} /></label>
              <label>Depozitul
                <select value={editing.warehouse} onChange={(e) => setEditing({ ...editing, warehouse: Number(e.target.value) })}>
                  {editing.warehouses.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
                </select>
              </label>
              <button className="primary big" disabled={!editing.title.trim()}>Salvează</button>
              <button type="button" className="big" onClick={() => setEditing(null)}>Renunță</button>
            </form>
          )}
        </>
      )}

      {view.tab === "counted" && (
        <>
          <ul className="count-list">
            {counted.map((row) => (
              <ProductRow key={row.product} row={row} active={row.product === activeProduct} onOpen={onOpenProduct}>
                {row.by ? ` · ${row.by}` : ""}{row.at ? ` · ${when(row.at)}` : ""}{row.notes ? ` · ${row.notes} ${row.notes === 1 ? "comentariu/poză" : "comentarii/poze"}` : ""}
              </ProductRow>
            ))}
          </ul>
          {!counted.length && <p className="muted">Nimic numărat încă. Alege primul produs din fila „Nomenclator”.</p>}
          {isAdmin && (
            <div className="count-admin">
              {open && <button type="button" className="big" onClick={admin("close", { title: "Închizi numărătoarea?", message: "Nu se mai poate scana până o redeschizi.", confirm: "Închide" })}>Închide numărătoarea</button>}
              {!open && !session.document && <button type="button" className="primary big" onClick={admin("make-document")}>Creează soldul inițial</button>}
              {!open && session.document && onOpenDocument && <button type="button" className="primary big" onClick={() => onOpenDocument("inventory", session.document)}>Deschide soldul inițial</button>}
              {!open && <button type="button" className="big" onClick={admin("reopen")}>Redeschide numărătoarea</button>}
            </div>
          )}
        </>
      )}

      {adding && (
        <ItemDialog
          kind="products" group={view.group} endpoint="/api/counts/product/" onClose={() => setAdding(false)}
          onSaved={(saved) => { setAdding(false); onChanged(); onOpenProduct(saved.id); }}
        />
      )}
    </section>
  );
}
