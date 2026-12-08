import React, { useEffect, useState } from "react";
import { ShieldCheck, ShieldOff } from "lucide-react";
import { request } from "../../lib/api.js";

/* Pornire: cod QR in aplicatia de pe telefon, apoi primul cod. Oprire: parola si un cod. */
export function TwoFactor({ onEnabled }) {
  const [enabled, setEnabled] = useState(null);
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => { request("/api/me/2fa/").then((data) => setEnabled(data.enabled)).catch((e) => setError(e.message)); }, []);
  const step = async (body, after) => {
    setError("");
    setNotice("");
    try {
      after(await request("/api/me/2fa/", { method: "POST", body }));
    } catch (e) {
      setError(e.message);
    }
  };
  const digits = (event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6));
  if (enabled === null) return error ? <p className="error" role="alert">{error}</p> : null;
  return (
    <section className="tile two-factor">
      <header className="card-head">
        <h2>Verificare în doi pași</h2>
        <span className={enabled ? "pill-state good" : "pill-state"}>{enabled ? "Pornită" : "Oprită"}</span>
      </header>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {!enabled && !setup && (
        <>
          <p className="muted">La intrare îți cere și un cod de 6 cifre din telefon. Cine îți află parola tot nu poate intra.</p>
          <button className="primary fit" onClick={() => step({ step: "start" }, setSetup)}><ShieldCheck size={17} aria-hidden="true" /> Pornește</button>
        </>
      )}
      {!enabled && setup && (
        <div className="qr-setup">
          <img className="qr" alt="Cod QR pentru aplicația de autentificare" src={`data:image/svg+xml;utf8,${encodeURIComponent(setup.qr)}`} />
          <div className="qr-steps">
            <p>1. Instalează pe telefon Google Authenticator sau Microsoft Authenticator.</p>
            <p>2. Scanează codul. Dacă nu poți, introdu manual cheia: <code className="secret">{setup.secret}</code></p>
            <form className="row-form" onSubmit={(e) => { e.preventDefault(); step({ step: "confirm", code }, () => { setEnabled(true); setSetup(null); setCode(""); setNotice("Verificarea în doi pași este pornită."); onEnabled?.(); }); }}>
              <label>3. Scrie codul afișat<input className="code-input" value={code} onChange={digits} inputMode="numeric" autoComplete="one-time-code" required minLength={6} /></label>
              <button className="primary">Confirmă</button>
            </form>
          </div>
        </div>
      )}
      {enabled && (
        <form className="row-form" onSubmit={(e) => { e.preventDefault(); step({ step: "disable", password, code }, () => { setEnabled(false); setPassword(""); setCode(""); setNotice("Verificarea în doi pași este oprită."); }); }}>
          <label>Parola<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required /></label>
          <label>Cod din telefon<input className="code-input" value={code} onChange={digits} inputMode="numeric" autoComplete="one-time-code" required minLength={6} /></label>
          <button><ShieldOff size={17} aria-hidden="true" /> Oprește</button>
        </form>
      )}
    </section>
  );
}
