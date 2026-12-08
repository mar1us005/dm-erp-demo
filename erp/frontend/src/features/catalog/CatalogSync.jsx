import React, { useCallback, useEffect, useRef, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { ago, syncState } from "./directoryActions.js";

const when = (value) => (value ? new Date(value).toLocaleString("ro-MD", { dateStyle: "short", timeStyle: "short" }) : "niciodată");

/* Ce inseamna fiecare diferenta si ce poate alege operatorul. */
export const CONFLICTS = {
  name_changed: {
    title: "Denumire schimbată în 1C",
    text: (c) => <>În DM: <b>{c.product?.name}</b><br />În 1C: <b>{c.name_1c}</b></>,
    choices: [["take_1c", "Ia denumirea din 1C"], ["keep_dm", "Păstrează DM (se scrie în 1C)"]],
  },
  new_in_1c: {
    title: "Produs nou în 1C",
    text: (c) => <><b>{c.code_1c}</b> {c.name_1c}</>,
    choices: [["import", "Adaugă în DM"], ["ignore", "Ignoră"]],
  },
  same_name: {
    title: "Aceeași denumire, alt cod",
    text: (c) => <>În DM: <b>{c.product?.code}</b> {c.product?.name}<br />În 1C: <b>{c.code_1c}</b> {c.name_1c}</>,
    choices: [["link", "Este același produs: leagă-le"], ["separate", "Sunt produse diferite"]],
  },
  code_taken: {
    title: "Codul este ocupat în 1C",
    text: (c) => <><b>{c.code_1c}</b> este deja în 1C la alt produs. În DM: {c.product?.name}</>,
    choices: [["new_code", "Dă-i alt cod"], ["link", "Este același produs: leagă-le"]],
  },
};

/** Starea sincronizarii si pornirea ei; dupa terminare reincarca lista si arata diferentele. */
export function useCatalogSync(company, enabled, onFinished) {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState("");
  const wasRunning = useRef(false);
  const action = useRef("");
  const manual = useRef(false);
  const finished = useRef(onFinished);
  finished.current = onFinished;

  const load = useCallback(async () => {
    if (!company || !enabled) return null;
    const data = await request(`/api/sync1c/products/?company=${company}`);
    setStatus(data);
    return data;
  }, [company, enabled]);

  useEffect(() => { load().catch((e) => setError(e.message)); }, [load]);
  useEffect(() => {
    if (!status?.running) {
      if (wasRunning.current && status) finished.current(status, action.current, manual.current);
      wasRunning.current = false;
      manual.current = false;
      if (!status) return undefined;
      // La zi: din minut in minut se vede daca agentul a gasit ceva nou in 1C.
      const idle = setInterval(() => load().catch(() => {}), 60000);
      return () => clearInterval(idle);
    }
    wasRunning.current = true;
    action.current = status.running_action || action.current;
    const timer = setInterval(() => load().catch((e) => setError(e.message)), 2000);
    return () => clearInterval(timer);
  }, [status, load]);

  const run = async (action) => {
    try {
      setError("");
      await request("/api/sync1c/jobs/", { method: "POST", body: { company, action } });
      manual.current = true;
      setStatus((s) => ({ ...s, running: true, running_action: action }));
    } catch (e) {
      setError(e.message);
    }
  };
  /* Citirea completa: aduce tot nomenclatorul din 1C si trimite si ce asteapta. E cea lenta. */
  const start = async () => {
    if (await confirmAction({
      title: "Citești tot din 1C?", confirm: "Citește 1C",
      message: "Se citește tot nomenclatorul din 1C: produse și parteneri noi, denumiri schimbate, solduri. Durează mai mult. Ce ai modificat în DM pleacă și el.",
    })) await run("sync");
  };
  /* Trimiterea: scrie in 1C doar ce s-a modificat in DM, fara sa citeasca nomenclatorul. E cea rapida. */
  const send = async () => {
    if (await confirmAction({
      title: "Trimiți modificările în 1C?", message: "Doar produsele, grupele și partenerii modificați în DM se scriu în baza 1C.", confirm: "Trimite",
    })) await run("send");
  };
  /* Doar citeste 1C si spune ce e nou acolo; nu scrie nimic. */
  const check = () => run("check");
  const save = async (body) => setStatus(await request(`/api/sync1c/products/?company=${company}`, { method: "PATCH", body: { company, ...body } }));
  return { status, error, setError, start, send, check, load, save };
}

export function SyncButton({ sync, onSettings, onConflicts }) {
  const { status } = sync;
  if (!status) return null;
  const state = syncState(status);
  const last = `Ultima sincronizare: ${when(status.job?.finished_at)}\nUltima verificare a 1C: ${when(status.checked_at)}`;
  return (
    <div className="sync-bar">
      {status.conflicts.length > 0 && (
        <button type="button" className="toggle warn" onClick={onConflicts}>{status.conflicts.length} diferențe</button>
      )}
      {state.mode === "todo" && state.send > 0 && (
        <button type="button" className="sync-button" onClick={sync.send} title={[...state.parts.filter((part) => !part.endsWith("în 1C")), last].join("\n")}>
          <span aria-hidden="true">↑</span>
          Trimite în 1C
          <span className="badge">{state.send}</span>
        </button>
      )}
      {state.mode === "todo" && (state.read > 0 || state.never) && (
        <button
          type="button" className={state.send > 0 ? "menu-plain" : "sync-button"} onClick={sync.start}
          title={[...state.parts.filter((part) => part.endsWith("în 1C")), last].join("\n")}
        >
          <span aria-hidden="true">↓</span>
          Citește 1C
          {state.read > 0 && <span className="badge">{state.read}</span>}
        </button>
      )}
      {["running", "checking", "sending"].includes(state.mode) && (
        <span className="sync-state" role="status">
          <span className="spin" aria-hidden="true">⟳</span>
          {{ checking: "Se verifică 1C…", sending: "Se trimite în 1C…", running: "Se citește 1C…" }[state.mode]}
        </span>
      )}
      {state.mode === "idle" && (
        <span className="sync-state" title={last}>
          <span className="dot ok" aria-hidden="true" />
          Sincronizat · {ago(status.checked_at ?? status.job?.finished_at)}
        </span>
      )}
      <button type="button" className="icon-button" aria-label="Setări sincronizare" title="Setări sincronizare" onClick={onSettings}>⚙</button>
    </div>
  );
}

export function ConflictsDialog({ sync, onClose, onResolved }) {
  const [busy, setBusy] = useState(null);
  const conflicts = sync.status?.conflicts ?? [];
  const choose = async (conflict, choice) => {
    setBusy(conflict.id);
    try {
      await request(`/api/sync1c/conflicts/${conflict.id}/`, { method: "POST", body: { choice } });
      const fresh = await sync.load();
      onResolved();
      if (!fresh?.conflicts.length) onClose();
    } catch (e) {
      sync.setError(e.message);
    } finally {
      setBusy(null);
    }
  };
  return (
    <Dialog
      title="Diferențe între DM și 1C"
      subtitle="Alege pentru fiecare. Produsele cu diferențe nu pleacă în 1C până nu alegi."
      onClose={onClose}
      footer={<button type="button" onClick={onClose}>Închide</button>}
    >
      {sync.error && <p className="error" role="alert">{sync.error}</p>}
      {conflicts.length === 0 && <p className="muted">Nicio diferență. Totul este la zi.</p>}
      <ul className="conflicts">
        {conflicts.map((c) => {
          const kind = CONFLICTS[c.kind];
          return (
            <li key={c.id}>
              <strong>{kind.title}</strong>
              <p>{kind.text(c)}</p>
              <div className="conflict-actions">
                {kind.choices.map(([choice, label], index) => (
                  <button key={choice} type="button" className={index === 0 ? "primary" : ""} disabled={busy === c.id} onClick={() => choose(c, choice)}>{label}</button>
                ))}
              </div>
            </li>
          );
        })}
      </ul>
    </Dialog>
  );
}

export function SyncSettingsDialog({ sync, onClose, onChanged }) {
  const { status } = sync;
  const include = async (url, id) => {
    try {
      await request(`${url}${id}/`, { method: "PATCH", body: { sync_1c: true } });
      await sync.load();
      onChanged();
    } catch (e) {
      sync.setError(e.message);
    }
  };
  const result = status?.job?.result ?? {};
  return (
    <Dialog
      title="Sincronizare cu 1C"
      size="small"
      onClose={onClose}
      footer={(
        <>
          {!status?.running && <button type="button" onClick={() => { onClose(); sync.check(); }} title="Doar citește 1C și spune ce e nou acolo">Verifică 1C acum</button>}
          {!status?.running && <button type="button" onClick={() => { onClose(); sync.start(); }} title="Aduce tot nomenclatorul din 1C; durează mai mult">Citește tot din 1C</button>}
          <button type="button" className="primary" onClick={onClose}>Gata</button>
        </>
      )}
    >
      {sync.error && <p className="error" role="alert">{sync.error}</p>}
      <label className="switch">
        <input type="checkbox" role="switch" checked={Boolean(status?.auto_new)} onChange={(e) => sync.save({ auto_new: e.target.checked })} />
        <span className="track" aria-hidden="true"><span className="thumb" /></span>
        <span>Adaugă automat produsele noi din 1C</span>
      </label>
      <p className="muted">Oprit: produsele noi din 1C apar la diferențe și le adaugi tu.</p>
      <label className="switch">
        <input type="checkbox" role="switch" checked={Boolean(status?.auto_send)} onChange={(e) => sync.save({ auto_send: e.target.checked })} />
        <span className="track" aria-hidden="true"><span className="thumb" /></span>
        <span>Trimite agentul în 1C imediat după salvare</span>
      </label>
      <p className="muted">Pornit: agentul nou își primește codul din 1C pe loc. Oprit: pleacă la următoarea „Trimite în 1C”.</p>

      <h3 className="dialog-section">Nu se trimit în 1C</h3>
      {status?.excluded_groups.length === 0 && status?.excluded_products.length === 0 && (
        <p className="muted">Nicio excepție. Clic dreapta pe un produs sau o grupă → „Nu trimite în 1C”.</p>
      )}
      <ul className="exceptions">
        {status?.excluded_groups.map((g) => (
          <li key={`g${g.id}`}><span>Grupa „{g.name}”</span><button type="button" className="link" onClick={() => include("/api/product-groups/", g.id)}>Trimite din nou</button></li>
        ))}
        {status?.excluded_products.map((p) => (
          <li key={`p${p.id}`}><span><b>{p.code}</b> {p.name}</span><button type="button" className="link" onClick={() => include("/api/products/", p.id)}>Trimite din nou</button></li>
        ))}
      </ul>

      <h3 className="dialog-section">Ultima sincronizare</h3>
      <p className="muted">
        {when(status?.job?.finished_at)}
        {status?.job?.state === "done" && ` · trimise ${result.products_sent ?? 0} produse, noi din 1C ${result.new_products ?? 0}`}
        {status?.job?.state === "error" && ` · eroare: ${status.job.message}`}
        <br />Cantitățile din 1C: {when(status?.balances_at)}
        <br />Ultima verificare a noutăților din 1C: {when(status?.checked_at)}
      </p>
    </Dialog>
  );
}
