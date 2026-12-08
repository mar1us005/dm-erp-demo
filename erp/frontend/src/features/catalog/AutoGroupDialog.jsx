import React, { useEffect, useMemo, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { confirmAction } from "../../components/Confirm.jsx";

/* Propunerile grupate pe categorie (primul nivel), cu totaluri; categoriile mari primele. */
export function byCategory(items) {
  const map = new Map();
  items.forEach((item, index) => {
    const name = item.path[0];
    const entry = map.get(name) ?? { name, count: 0, items: [] };
    entry.count += item.count;
    entry.items.push({ ...item, index });
    map.set(name, entry);
  });
  return [...map.values()].sort((a, b) => b.count - a.count);
}

/** Organizarea categoriilor: propune calea (categorie › subcategorie › al treilea nivel) dupa denumirea produselor,
    pentru produsele fara grupa si cele din grupe „doar DM”. Dosarele din 1C nu se ating; se aseaza doar in DM. */
export function AutoGroupDialog({ onClose, onDone }) {
  const [data, setData] = useState(null);
  const [off, setOff] = useState(() => new Set());
  const [foldersOff, setFoldersOff] = useState(() => new Set());
  const [open, setOpen] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  useEffect(() => {
    request("/api/product-groups/auto/").then(setData).catch((e) => setError(e.message));
  }, []);
  const items = data?.items ?? [];
  const folders = data?.folders ?? [];
  const categories = useMemo(() => byCategory(items), [items]);
  const chosen = items.filter((_, index) => !off.has(index));
  const chosenFolders = folders.filter((folder) => !foldersOff.has(folder.id));
  const total = chosen.reduce((sum, item) => sum + item.count, 0);
  const moving = chosen.reduce((sum, item) => sum + (item.moved ?? 0), 0);

  const toggle = (indexes, value) => setOff((set) => {
    const next = new Set(set);
    indexes.forEach((index) => (value ? next.delete(index) : next.add(index)));
    return next;
  });
  const rename = (index, level, value) => setData((current) => ({
    ...current,
    items: current.items.map((item, i) => {
      const same = level === 0 ? item.path[0] === current.items[index].path[0] : i === index;
      if (!same) return item;
      const path = [...item.path];
      path[level] = value;
      return { ...item, path };
    }),
  }));
  const apply = async () => {
    if (!(await confirmAction({
      title: `Muți ${total} produse în categorii?`,
      message: `${moving ? `${moving} dintre ele ies din grupa de acum. ` : ""}Grupele „doar DM” rămase goale se șterg. Dosarele din 1C nu se ating.`,
      confirm: "Aplică",
    }))) return;
    setBusy(true);
    setError("");
    try {
      setResult(await request("/api/product-groups/auto/", {
        method: "POST",
        body: { items: chosen.map(({ path, products }) => ({ path, products })), folders: chosenFolders },
      }));
      onDone();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      title="Organizează categoriile"
      subtitle="După cum încep denumirile produselor. Se mută doar produsele fără grupă și cele din grupele „doar DM”; dosarele din 1C și produsele lor rămân neatinse."
      onClose={onClose}
      dirty={!result && (off.size > 0 || foldersOff.size > 0)}
      footer={result ? <button type="button" className="primary" onClick={onClose}>Gata</button> : (
        <>
          <button type="button" onClick={onClose}>Anulează</button>
          <button type="button" className="primary" disabled={(!total && !chosenFolders.length) || busy} onClick={apply}>
            {busy ? "Se aplică…" : `Aplică pentru ${total} produse`}
          </button>
        </>
      )}
    >
      {error && <p className="error" role="alert">{error}</p>}
      {result && (
        <p className="notice">
          Am așezat {result.moved} produse, am creat {result.groups} grupe și am șters {result.removed} grupe rămase goale.
          {result.placed ? ` ${result.placed} dosare din 1C sunt acum sub categoria lor (în 1C au rămas neschimbate).` : ""}
          {" "}Ce n-a fost recunoscut e la „Fără grupă”.
        </p>
      )}
      {!result && data === null && !error && <p className="muted">Se analizează denumirile…</p>}
      {!result && data && !items.length && !folders.length && <p className="muted">Totul este deja la locul lui.</p>}
      {!result && moving > 0 && <p className="muted">Din care {moving} produse se mută din grupa lor de acum.</p>}
      {!result && categories.length > 0 && (
        <ul className="autogroup">
          {categories.map((category) => {
            // Cheia nu e numele: altfel campul isi pierde focusul cand redenumesti categoria.
            const id = category.items[0].index;
            const indexes = category.items.map((item) => item.index);
            const allOn = indexes.every((index) => !off.has(index));
            const someOn = indexes.some((index) => !off.has(index));
            return (
              <li key={id}>
                <div className="autogroup-row category">
                  <input type="checkbox" aria-label={`Folosește ${category.name}`} checked={allOn} ref={(el) => el && (el.indeterminate = someOn && !allOn)} onChange={(e) => toggle(indexes, e.target.checked)} />
                  <input className="autogroup-name" aria-label="Denumirea categoriei" value={category.name} onChange={(e) => rename(id, 0, e.target.value)} />
                  <span className="count">{category.count}</span>
                  <button type="button" className="link" onClick={() => setOpen(open === id ? null : id)}>{open === id ? "Ascunde" : `${category.items.length} subcategorii`}</button>
                </div>
                {open === id && (
                  <ul>
                    {category.items.map((item) => {
                      const last = item.path.length - 1;
                      return (
                        <li key={item.index} className="autogroup-row">
                          <input type="checkbox" aria-label={`Folosește ${item.path.slice(1).join(" › ")}`} checked={!off.has(item.index)} onChange={(e) => toggle([item.index], e.target.checked)} />
                          <span className="autogroup-path">
                            {item.path.slice(1, last).map((part) => <span key={part} className="muted">{part} › </span>)}
                            <input className="autogroup-name" aria-label="Denumirea grupei" value={item.path[last]} onChange={(e) => rename(item.index, last, e.target.value)} />
                          </span>
                          <span className="count" title={item.moved ? `${item.moved} se mută din altă grupă` : ""}>{item.count}{item.moved ? " ↺" : ""}</span>
                          <span className="muted autogroup-sample" title={item.sample.join("\n")}>{item.sample.slice(0, 2).join(" · ")}</span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {!result && folders.length > 0 && (
        <>
          <h3 className="dialog-section">Dosarele din 1C, așezate sub categorii</h3>
          <p className="muted">Doar în DM; în 1C rămân exact unde sunt.</p>
          <ul className="autogroup">
            {folders.map((folder) => (
              <li key={folder.id} className="autogroup-row folder">
                <input type="checkbox" aria-label={`Așază ${folder.name}`} checked={!foldersOff.has(folder.id)}
                  onChange={(e) => setFoldersOff((set) => { const next = new Set(set); if (e.target.checked) next.delete(folder.id); else next.add(folder.id); return next; })} />
                <span>{folder.name}</span>
                <span className="muted">→ {folder.parent}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Dialog>
  );
}
