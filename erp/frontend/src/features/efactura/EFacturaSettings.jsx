import { DateInput } from "../../components/DateInput.jsx";
import React, { useEffect, useState } from "react";
import { request } from "../../lib/api.js";
import { quarter } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";

/* Accesul la e-Factura. Parola se scrie aici si nu se mai afiseaza niciodata. */
export function EFacturaSettings() {
  const refs = useRefs();
  const [access, setAccess] = useState(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    request("/api/efactura/settings/").then((data) => { setAccess(data); setUsername(data.username); }).catch((e) => setError(e.message));
  }, []);
  const attempt = async (work) => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await work();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  const save = (event) => {
    event.preventDefault();
    attempt(async () => {
      setAccess(await request("/api/efactura/settings/", { method: "POST", body: { username, password } }));
      setPassword("");
      setNotice("Datele au fost salvate.");
    });
  };
  const check = () => attempt(async () => {
    const info = await request("/api/efactura/check/", { method: "POST", body: { company: refs.companies[0]?.id } });
    setNotice(`Conexiunea funcționează. SFS a răspuns: ${info.name}.`);
  });
  const [[from, to], setPeriod] = useState(quarter);
  const [logs, setLogs] = useState(null);
  const loadLogs = () => attempt(async () => setLogs(await request(`/api/efactura/logs/?date_from=${from}&date_to=${to}`)));
  return (
    <section className="content">
      <h2>Acces e-Factura</h2>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {access && (
        <form onSubmit={save} className="card grid">
          <label>Utilizator API<input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" required /></label>
          <label>Parolă API<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" placeholder={access.has_password ? "Salvată. Scrie doar dacă o schimbi." : ""} required={!access.has_password} /></label>
          <button className="primary" disabled={busy}>Salvează</button>
          <button type="button" disabled={busy || !access.has_password} onClick={check}>Verifică conexiunea</button>
        </form>
      )}
      {access && <p>Serviciu: {access.url}. Verificarea doar citește datele firmei și nu trimite facturi.</p>}
      {access && (
        <>
          <h2>Jurnalul cererilor la SFS</h2>
          <div className="tools">
            <label className="row">De la<DateInput value={from} onChange={(e) => setPeriod([e.target.value, to])} /></label>
            <label className="row">până la<DateInput value={to} onChange={(e) => setPeriod([from, e.target.value])} /></label>
            <button disabled={busy} onClick={loadLogs}>Arată jurnalul</button>
          </div>
          {logs && (
            <div className="scroll">
              <table>
                <thead><tr><th>Ora</th><th>Metodă</th><th>Utilizator</th><th>Stare</th><th>Eroare</th></tr></thead>
                <tbody>
                  {logs.map((row, i) => <tr key={i}><td>{row.started.slice(0, 19).replace("T", " ")}</td><td>{row.method}</td><td>{row.username}</td><td>{row.status}</td><td>{row.error}</td></tr>)}
                  {logs.length === 0 && <tr><td colSpan="5">Nicio cerere în această perioadă.</td></tr>}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
