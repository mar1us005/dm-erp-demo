import React, { useEffect, useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { useList } from "../../hooks/useList.js";
import { deviceName, when } from "../../lib/device.js";
import { request } from "../../lib/api.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { useRefs } from "../../state/refs.js";
import { DeviceList } from "./Devices.jsx";
import { TwoFactor } from "./TwoFactor.jsx";

const BLANK = { current: "", next: "", again: "" };

/* Filele contului: fiecare comanda din meniul contului deschide una. */
export const ACCOUNT_TABS = [["profile", "Profil"], ["security", "Securitate"], ["devices", "Dispozitive"], ["logins", "Conectări"]];

export function Account({ tab, asked }) {
  const { me, reloadMe } = useRefs();
  const [name, setName] = useState(me.name || "");
  const [nameNotice, setNameNotice] = useState("");
  const logins = useList("/api/me/logins/").rows;
  // Fiecare comanda din meniul contului deschide fila ei; „asked” face ca a doua alegere sa schimbe fila si cand
  // fereastra e deja deschisa.
  const [page, setPage] = useState(ACCOUNT_TABS.some(([code]) => code === tab) ? tab : "profile");
  useEffect(() => { if (ACCOUNT_TABS.some(([code]) => code === tab)) setPage(tab); }, [tab, asked]);
  const [closed, setClosed] = useState("");
  const [devicesVersion, setDevicesVersion] = useState(0);
  const closeOthers = async () => {
    if (!(await confirmAction({ title: "Deconectezi celelalte dispozitive?", message: "Rămâne conectat doar acesta. Fă asta dacă vezi o intrare pe care nu o recunoști, apoi schimbă parola.", confirm: "Deconectează" }))) return;
    const answer = await request("/api/me/sessions/close-others/", { method: "POST" });
    setClosed(answer.closed ? `${answer.closed} ${answer.closed === 1 ? "dispozitiv deconectat" : "dispozitive deconectate"}.` : "Niciun alt dispozitiv nu era conectat.");
    setDevicesVersion((n) => n + 1);
  };
  const saveName = async (event) => {
    event.preventDefault();
    setNameNotice("");
    try {
      await request("/api/me/", { method: "PATCH", body: { name } });
      setNameNotice("Numele a fost schimbat.");
      reloadMe?.();
    } catch (e) {
      setNameNotice(e.message);
    }
  };
  const [form, setForm] = useState(BLANK);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const set = (name) => (event) => setForm({ ...form, [name]: event.target.value });
  const submit = async (event) => {
    event.preventDefault();
    setNotice("");
    if (form.next !== form.again) {
      setError("Parolele noi nu coincid.");
      return;
    }
    try {
      await request("/api/me/password/", { method: "POST", body: { current: form.current, new: form.next } });
      setForm(BLANK);
      setError("");
      setNotice("Parola a fost schimbată. Celelalte dispozitive au fost deconectate.");
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <section className="content scrolling my-account">
      <header>
        <h2>Contul meu</h2>
        <p className="muted">{me.name ? `${me.name} · ` : ""}utilizator {me.username} · rol {me.role_title}</p>
      </header>
      <nav className="doc-tabs" aria-label="Contul meu">
        {ACCOUNT_TABS.map(([code, title]) => (
          <button key={code} type="button" className={page === code ? "active" : ""} aria-current={page === code ? "page" : undefined} onClick={() => setPage(code)}>{title}</button>
        ))}
      </nav>
      {page === "profile" && (
        <section className="tile">
          <h2>Numele afișat</h2>
          {nameNotice && <p className="notice" role="status">{nameNotice}</p>}
          <form onSubmit={saveName} className="grid">
            <label>Numele tău, cum apare în documente și jurnale<input value={name} maxLength={150} onChange={(e) => setName(e.target.value)} autoComplete="name" /></label>
            <button className="primary" disabled={name.trim() === (me.name || "")}>Salvează numele</button>
          </form>
        </section>
      )}
      {page === "security" && (
        <>
          <section className="tile">
            <h2>Parola</h2>
            {error && <p className="error" role="alert">{error}</p>}
            {notice && <p className="notice" role="status">{notice}</p>}
            <form onSubmit={submit} className="grid">
              <label>Parola actuală<input type="password" value={form.current} onChange={set("current")} autoComplete="current-password" required /></label>
              <label>Parola nouă<input type="password" value={form.next} onChange={set("next")} autoComplete="new-password" minLength={10} required /></label>
              <label>Repetă parola nouă<input type="password" value={form.again} onChange={set("again")} autoComplete="new-password" minLength={10} required /></label>
              <button className="primary">Schimbă parola</button>
            </form>
          </section>
          <TwoFactor />
        </>
      )}
      {page === "devices" && (
        <section className="tile wide-tile">
          <header className="card-head">
            <h2>Dispozitivele mele</h2>
            <button type="button" onClick={closeOthers}>Deconectează celelalte dispozitive</button>
          </header>
          {closed && <p className="notice" role="status">{closed}</p>}
          <DeviceList mine key={devicesVersion} />
        </section>
      )}
      {page === "logins" && (
        <section className="tile wide-tile">
          <h2>Ultimele intrări în contul meu</h2>
          <div className="scroll">
            <table>
              <thead><tr><th></th><th>Când</th><th>Rezultat</th><th>Adresă IP</th><th>Dispozitiv</th></tr></thead>
              <tbody>
                {logins.map((row) => (
                  <tr key={row.id}>
                    <td className="icon">{row.ok ? <CheckCircle2 size={15} color="var(--credit)" aria-label="Reușită" /> : <XCircle size={15} color="var(--debit)" aria-label="Eșuată" />}</td>
                    <td>{when(row.time)}</td>
                    <td>{row.ok ? `Intrare${row.reason ? `, ${row.reason}` : ""}` : row.reason}</td>
                    <td>{row.ip || "—"}</td>
                    <td>{row.device || deviceName(row.user_agent)}</td>
                  </tr>
                ))}
                {!logins.length && <tr><td colSpan="5" className="muted">Nicio intrare înregistrată.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </section>
  );
}
