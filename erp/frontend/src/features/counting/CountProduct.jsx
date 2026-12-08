import React, { useEffect, useRef, useState } from "react";
import { request } from "../../lib/api.js";
import { cleanSerial } from "../../lib/format.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { ItemDialog } from "../catalog/ItemDialog.jsx";
import { shrink, useScanFocus, when } from "./countTools.js";

/**
 * Un produs in numarare: scanezi seriile (sau scrii cantitatea), adaugi comentarii si poze, apoi „Finalizează”.
 * Campul de scanare ramane activ, iar scanarea codului altui produs trece direct la acel produs.
 */
export function CountProduct({ root, session, detail, error, flash, hint, act, onBack, onFlash, onEdited, onOpenProduct }) {
  const [code, setCode] = useState("");
  const [qty, setQty] = useState(detail.qty === "0" ? "" : detail.qty);
  const [keyboard, setKeyboard] = useState(false);
  const [noting, setNoting] = useState(null);
  const [editing, setEditing] = useState(null);
  const [photos, setPhotos] = useState({});
  const box = useRef(null);
  const done = detail.status === "done";
  const open = session.status === "open" && !done;
  const busy = Boolean(noting || editing);
  // Campul de scanare ramane activ dupa orice actiune, ca scanerul sa scrie mereu in el.
  useEffect(() => { if (open && !busy) box.current?.focus({ preventScroll: true }); }, [detail, open, busy]);
  useScanFocus(box, root, open && !busy && detail.tracks_serials);
  // Cantitatea schimbata de pe alt aparat apare si aici, daca nu o scrii chiar acum.
  useEffect(() => { if (document.activeElement !== box.current) setQty(detail.qty === "0" ? "" : detail.qty); }, [detail.qty]);

  const scan = async (event) => {
    event.preventDefault();
    const number = cleanSerial(code);
    setCode("");
    if (!number) return;
    const next = await act({ action: "scan", number });
    if (next) onFlash(`${number} · ${next.qty} ${Number(next.qty) === 1 ? "serie" : "serii"}`);
  };
  /* Omul a vazut avertizarea si confirma ca seria e buna. O scanare noua, in schimb, lasa seria ciudata pe dinafara. */
  const addAnyway = async () => {
    const { number } = hint.odd;
    const next = await act({ action: "scan", number, force: true });
    if (next) onFlash(`${number} · ${next.qty} ${Number(next.qty) === 1 ? "serie" : "serii"}`);
  };
  const remove = async (number) => {
    if (await confirmAction({ title: "Ștergi seria?", message: number, confirm: "Șterge", danger: true })) act({ action: "remove", number }, { quiet: true });
  };
  const clear = async () => {
    if (await confirmAction({ title: "Ștergi toate seriile?", message: `${detail.serials.length} serii se șterg, ca să scanezi produsul din nou.`, confirm: "Șterge tot", danger: true })) act({ action: "clear" }, { quiet: true });
  };
  const drop = async () => {
    const ask = { title: "Anulezi scanarea acestui produs?", message: "Produsul iese din numărătoare: se șterg seriile, comentariile și pozele lui din această inventariere.", confirm: "Anulează scanarea", danger: true };
    if ((await confirmAction(ask)) && (await act({ action: "drop" }, { quiet: true }))) onBack();
  };
  const finish = async () => { if (await act({ action: "finish" })) onBack(); };
  const saveNote = async (event) => {
    event.preventDefault();
    const body = { action: "note", text: noting.text, serial: noting.serial };
    if (noting.file) {
      try { Object.assign(body, { photo: await shrink(noting.file), photo_type: "image/jpeg" }); } catch (e) { onFlash(e.message); return; }
    }
    if (await act(body, { quiet: true })) setNoting(null);
  };
  const showPhoto = async (note) => {
    if (photos[note.id]) { setPhotos({ ...photos, [note.id]: null }); return; }
    const file = await request(`/api/counts/${session.id}/photos/${note.id}/?inline=1`);
    setPhotos({ ...photos, [note.id]: `data:${file.type};base64,${file.data}` });
  };
  const edit = async () => setEditing(await request(`/api/counts/product/${detail.product}/data/`));
  const counted = detail.status !== "" && (detail.serials.length > 0 || detail.notes.length > 0 || detail.qty !== "0" || done);

  return (
    <section className="count">
      <header className="count-head">
        <button type="button" className="back" onClick={onBack} aria-label="Înapoi la produse">‹</button>
        <div><h1>{detail.name}</h1><p className="muted">{detail.code}{detail.barcode ? ` · ${detail.barcode}` : ""}</p></div>
      </header>
      <p className={`count-total${done ? " is-done" : ""}`}><strong>{detail.tracks_serials ? detail.serials.length : Number(detail.qty)}</strong> {detail.tracks_serials ? (detail.serials.length === 1 ? "serie" : "serii") : detail.unit}{done ? " · finalizat" : ""}</p>
      {error && <p className="count-error" role="alert">{error}</p>}
      {hint?.found && !error && (
        <p className="count-error" role="alert">
          Seria {hint.found.number} este deja scanată la {hint.found.name}.
          <button type="button" className="link" onClick={() => onOpenProduct(hint.found.product)}>Deschide produsul</button>
        </p>
      )}
      {hint?.odd && !error && (
        <div className="count-warn" role="alert">
          <p>Seria <span className="sn">{hint.odd.number}</span> nu seamănă cu prima scanată la acest produs (<span className="sn">{hint.odd.like}</span>). Verifică dacă ai scanat codul potrivit.</p>
          <button type="button" className="big" onClick={addAnyway}>Adaugă oricum</button>
        </div>
      )}
      {flash && !error && !hint && <p className="count-ok" role="status">{flash}</p>}

      {open && detail.tracks_serials && (
        <form className="count-scan" onSubmit={scan}>
          <input ref={box} aria-label="Scanează seria" placeholder="Scanează seria" value={code} onChange={(e) => setCode(e.target.value)} inputMode={keyboard ? "text" : "none"} autoCapitalize="characters" autoComplete="off" enterKeyHint="done" />
          <button type="button" onClick={() => { setKeyboard(!keyboard); box.current?.focus(); }} aria-pressed={keyboard} title="Arată sau ascunde tastatura de pe ecran">⌨</button>
        </form>
      )}
      {open && !detail.tracks_serials && (
        <form className="count-scan" onSubmit={(e) => { e.preventDefault(); act({ action: "quantity", qty }); }}>
          <input ref={box} aria-label="Cantitatea" type="number" min="0" step="0.001" inputMode="decimal" placeholder={`Cantitatea, ${detail.unit}`} value={qty} onChange={(e) => setQty(e.target.value)} />
          <button>Salvează</button>
        </form>
      )}

      {session.status === "open" && (done
        ? <button type="button" className="big" onClick={() => act({ action: "reopen" }, { quiet: true })}>Redeschide produsul</button>
        : <button type="button" className="primary big" onClick={finish}>Finalizează produsul</button>)}

      {detail.tracks_serials && (
        <ol className="count-serials" reversed>
          {[...detail.serials].reverse().map((s) => (
            <li key={s.number}>
              <span className="sn">{s.number}</span>
              <span className="muted">{s.by ? `${s.by} · ` : ""}{when(s.at)}</span>
              {open && <button type="button" onClick={() => setNoting({ text: "", serial: s.number, file: null })} aria-label={`Comentariu la ${s.number}`}>✎</button>}
              {open && <button type="button" className="del" onClick={() => remove(s.number)} aria-label={`Șterge ${s.number}`}>×</button>}
            </li>
          ))}
        </ol>
      )}

      {detail.notes.length > 0 && (
        <ul className="count-notes">
          {detail.notes.map((note) => (
            <li key={note.id}>
              <p>{note.serial && <span className="sn">{note.serial} </span>}{note.text}</p>
              <p className="muted">{note.by} · {when(note.at)}
                {note.photo && <button type="button" className="link" onClick={() => showPhoto(note)}>{photos[note.id] ? "ascunde poza" : "vezi poza"}</button>}
                {session.status === "open" && <button type="button" className="link" onClick={() => act({ action: "remove-note", note: note.id }, { quiet: true })}>șterge</button>}
              </p>
              {photos[note.id] && <img src={photos[note.id]} alt={`Fotografie la ${detail.name}`} />}
            </li>
          ))}
        </ul>
      )}

      {session.status === "open" && (
        <div className="count-tools">
          <button type="button" onClick={() => setNoting({ text: "", serial: "", file: null })}>Comentariu sau poză</button>
          <button type="button" onClick={edit}>Modifică produsul</button>
          {open && detail.tracks_serials && detail.serials.length > 0 && <button type="button" className="danger-text" onClick={clear}>Șterge tot și rescanează</button>}
          {counted && <button type="button" className="danger-text" onClick={drop}>Anulează scanarea</button>}
        </div>
      )}

      {noting && (
        <form className="count-card count-sheet" onSubmit={saveNote}>
          <strong>{noting.serial ? `Comentariu la ${noting.serial}` : "Comentariu la produs"}</strong>
          <textarea autoFocus rows="3" placeholder="Ce ai constatat" maxLength={500} value={noting.text} onChange={(e) => setNoting({ ...noting, text: e.target.value })} />
          <label className="count-photo">{noting.file ? `Poză: ${noting.file.name}` : "Fă o poză"}
            <input type="file" accept="image/*" capture="environment" onChange={(e) => setNoting({ ...noting, file: e.target.files[0] ?? null })} />
          </label>
          <button className="primary big" disabled={!noting.text.trim() && !noting.file}>Salvează</button>
          <button type="button" className="big" onClick={() => setNoting(null)}>Renunță</button>
        </form>
      )}
      {editing && (
        <ItemDialog
          kind="products" row={editing} endpoint="/api/counts/product/" onClose={() => setEditing(null)}
          note={!editing.barcode_only ? "" : "La un produs care există deja poți schimba doar codul de bare. Denumirea și restul le schimbă operatorul."}
          onSaved={() => { setEditing(null); onEdited(); }}
        />
      )}
    </section>
  );
}
