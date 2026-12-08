import { DateInput } from "../components/DateInput.jsx";
import React, { useEffect, useRef, useState } from "react";
import { request } from "../lib/api.js";
import { today } from "../lib/format.js";
import { shownDay } from "../lib/workDate.js";

const ROMAN = ["I", "II", "III", "IV"];

/** Perioada curenta ca in TN: trimestrul si anul. */
export function period(date = new Date()) {
  return `trimestrul ${ROMAN[Math.floor(date.getMonth() / 3)]} ${date.getFullYear()}`;
}

/** Starea legaturii cu 1C pentru bara de stare. */
export function syncLabel(status) {
  if (!status) return null;
  const label = baseLabel(status);
  return label && { ...label, text: status.base ? `${label.text} · baza: ${status.base}` : label.text };
}

function baseLabel(status) {
  if (status.running) return { tone: "busy", text: "1C: se sincronizează…" };
  const finished = status.job?.finished_at;
  if (status.job?.state === "error") return { tone: "error", text: "1C: ultima sincronizare a eșuat" };
  if (!finished) return { tone: "idle", text: "1C: nesincronizat încă" };
  const time = new Date(finished).toLocaleTimeString("ro-MD", { hour: "2-digit", minute: "2-digit" });
  const waiting = status.pending + status.errors;
  return { tone: waiting ? "idle" : "ok", text: waiting ? `1C: ${waiting} în așteptare, ultima la ${time}` : `1C sincronizat la ${time}` };
}

/** Ziua de dinaintea celei date, ca text AAAA-LL-ZZ. */
export function dayBefore(day) {
  const date = new Date(`${day}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() - 1);
  return date.toISOString().slice(0, 10);
}

/* Bara de stare TN: indiciu, utilizator, data de lucru, perioada si 1C. Data si 1C au cate un popup la clic. */
export function StatusBar({ user, company, showSync, hint, admin, onAlerts, workDay, onPickDay, lockedUntil, onSync }) {
  const [status, setStatus] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [open, setOpen] = useState("");
  const [other, setOther] = useState("");
  const ref = useRef(null);
  // Administratorul vede aici cate lucruri cer atentie; clicul deschide „Starea sistemului”.
  useEffect(() => {
    if (!admin) return undefined;
    const load = () => request("/api/system/alerts/").then(setAlerts).catch(() => setAlerts([]));
    load();
    const timer = setInterval(load, 300000);
    // „Starea sistemului” anunta cand s-a schimbat ceva, ca numarul de aici sa nu ramana in urma.
    window.addEventListener("dm-alerts", load);
    return () => { clearInterval(timer); window.removeEventListener("dm-alerts", load); };
  }, [admin]);
  useEffect(() => {
    if (!showSync || !company) return undefined;
    const load = () => request(`/api/sync1c/products/?company=${company}`).then(setStatus).catch(() => setStatus(null));
    load();
    const timer = setInterval(load, 60000);
    return () => clearInterval(timer);
  }, [showSync, company]);
  useEffect(() => {
    if (!open) return undefined;
    const away = (event) => { if (!ref.current?.contains(event.target)) setOpen(""); };
    const escape = (event) => { if (event.key === "Escape") setOpen(""); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", escape); };
  }, [open]);
  const sync = syncLabel(status);
  const now = today();
  const day = workDay || now;
  const dayText = `Data de lucru: ${shownDay(day)}`;
  const closed = (value) => Boolean(lockedUntil && value <= lockedUntil);
  const choose = (value) => { if (!closed(value)) { onPickDay?.(value); setOpen(""); } };
  const yesterday = dayBefore(now);
  return (
    <footer className="statusbar" ref={ref}>
      <span className="hint">{hint}</span>
      <span>Utilizator: <b>{user}</b></span>
      {admin ? (
        <span className="pop-anchor">
          <button type="button" className={day === now ? "work-day" : "work-day other"} aria-expanded={open === "day"} onClick={() => { setOther(day); setOpen(open === "day" ? "" : "day"); }} title="Schimbă data de lucru">{dayText}</button>
          {open === "day" && (
            <div className="status-pop" role="dialog" aria-label="Data de lucru">
              <strong>Data de lucru</strong>
              <div className="chips">
                <button type="button" className={day === now ? "active" : ""} onClick={() => choose(now)}>Azi</button>
                <button type="button" className={day === yesterday ? "active" : ""} disabled={closed(yesterday)} onClick={() => choose(yesterday)}>Ieri</button>
              </div>
              <form className="row-form" onSubmit={(event) => { event.preventDefault(); choose(other); }}>
                <DateInput aria-label="Altă zi" required value={other} onChange={(e) => setOther(e.target.value)} />
                <button className="primary" disabled={!other || closed(other)}>Alege</button>
              </form>
              {closed(other) && <p className="error" role="alert">Perioada este închisă până la {shownDay(lockedUntil)}.</p>}
              <p className="muted small">Documentele noi primesc această zi. Revine la azi când ieși din cont.</p>
            </div>
          )}
        </span>
      ) : <span>{dayText}</span>}
      <span>Perioada: {period()}</span>
      {alerts.length > 0 && (
        <button type="button" className="alerts" onClick={onAlerts} title={alerts.map((row) => `${row.title}: ${row.text}`).join("\n")}>
          {alerts.length} {alerts.length === 1 ? "avertizare" : "avertizări"}
        </button>
      )}
      {sync && (
        <span className="pop-anchor">
          <button type="button" className={`sync ${sync.tone}`} aria-expanded={open === "sync"} onClick={() => setOpen(open === "sync" ? "" : "sync")}><i aria-hidden="true" />{sync.text}</button>
          {open === "sync" && (
            <div className="status-pop right" role="dialog" aria-label="Legătura cu 1C">
              <strong>Legătura cu 1C</strong>
              <ul className="rows">
                <li><span>Baza în lucru</span><b>{status.base || "neconfigurată"}</b></li>
                <li><span>De trimis</span><b>{status.pending ?? 0}</b></li>
                <li><span>Cu erori</span><b>{status.errors ?? 0}</b></li>
              </ul>
              <button type="button" className="primary" onClick={() => { setOpen(""); onSync?.(); }}>Deschide sincronizarea</button>
            </div>
          )}
        </span>
      )}
    </footer>
  );
}
