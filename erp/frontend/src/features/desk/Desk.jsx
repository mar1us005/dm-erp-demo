import { DateInput } from "../../components/DateInput.jsx";
import React, { useEffect, useState } from "react";
import { Lock } from "lucide-react";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { when } from "../../lib/device.js";
import { today } from "../../lib/format.js";
import { shownDay } from "../../lib/workDate.js";

/* Despre DM: versiunea, ce e nou si tastele, pentru orice utilizator. */
export function AboutDialog({ onClose, tab: first = "about" }) {
  const [info, setInfo] = useState(null);
  const [tab, setTab] = useState(first);
  const [error, setError] = useState("");
  useEffect(() => { request("/api/about/").then(setInfo).catch((e) => setError(e.message)); }, []);
  return (
    <Dialog title="Despre DM" size="medium" onClose={onClose} footer={<button type="button" className="primary" onClick={onClose}>Închide</button>}>
      <nav className="doc-tabs" aria-label="Despre DM">
        {[["about", "Versiune"], ["news", "Ce e nou"]].map(([key, title]) => (
          <button key={key} type="button" className={tab === key ? "active" : ""} onClick={() => setTab(key)}>{title}</button>
        ))}
      </nav>
      {error && <p className="error" role="alert">{error}</p>}
      {info && tab === "about" && (
        <ul className="rows">
          <li><span>Versiunea</span><b>{info.version}</b></li>
          <li><span>Publicată</span><b>{info.published ? when(info.published) : "—"}</b></li>
          <li><span>Serverul</span><b>{info.server}</b></li>
          {info.onec_base && <li><span>Baza 1C în lucru</span><b>{info.onec_base}</b></li>}
        </ul>
      )}
      {tab === "about" && <p className="muted small about-author">Autor: Dicusară Marius</p>}
      {info && tab === "news" && info.news.map((entry) => (
        <section key={entry.date} className="news">
          <h3>{entry.date}</h3>
          <ul>{entry.items.map((item) => <li key={item}>{item}</li>)}</ul>
        </section>
      ))}
    </Dialog>
  );
}

/* Ecranul blocat: acopera tot pana la parola. Serverul refuza orice cerere a acestei sesiuni cat e blocata. */
export function LockScreen({ user, onUnlocked, onLogout }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    try {
      await request("/api/me/unlock/", { method: "POST", body: { password } });
      onUnlocked();
    } catch (e) {
      setError(e.message);
      setPassword("");
    }
    setBusy(false);
  };
  return (
    <div className="lock-screen" role="dialog" aria-modal="true" aria-label="Ecran blocat">
      <form className="login-card" onSubmit={submit}>
        <Lock size={28} aria-hidden="true" />
        <h1>Ecran blocat</h1>
        <p className="muted">{user}, scrie parola ca să continui. Ferestrele deschise au rămas cum le-ai lăsat.</p>
        {error && <p className="error" role="alert">{error}</p>}
        <label>Parola<input autoFocus type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        <button className="primary" disabled={busy || !password}>Deblochează</button>
        <button type="button" className="link" onClick={onLogout}>Ieșire din cont</button>
      </form>
    </div>
  );
}

/* Data de lucru: ziua pe care o primesc documentele noi. Doar pentru administrator si doar pana la iesire. */
export function WorkDateDialog({ current, lockedUntil, onSave, onClose }) {
  const [day, setDay] = useState(current);
  const closed = lockedUntil && day <= lockedUntil;
  const submit = (event) => {
    event.preventDefault();
    if (!closed) onSave(day);
  };
  return (
    <Dialog
      title="Data de lucru"
      subtitle="Documentele noi primesc această zi. La ieșirea din cont revine singură la ziua de azi."
      size="small"
      onClose={onClose}
      footer={(
        <>
          <button type="button" onClick={onClose}>Anulează</button>
          {current !== today() && <button type="button" onClick={() => onSave(today())}>Revino la azi</button>}
          <button className="primary" form="work-date-form" disabled={!day || closed}>Alege ziua</button>
        </>
      )}
    >
      <form id="work-date-form" onSubmit={submit}>
        <label>Ziua
          <DateInput data-autofocus required value={day} onChange={(e) => setDay(e.target.value)} />
        </label>
        {closed && <p className="error" role="alert">Perioada este închisă până la {shownDay(lockedUntil)}. Alege o zi de după.</p>}
      </form>
    </Dialog>
  );
}
