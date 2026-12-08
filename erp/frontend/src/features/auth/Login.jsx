import React, { useRef, useState } from "react";
import { Eye, EyeOff, ShieldCheck } from "lucide-react";
import { login } from "../../lib/api.js";
import { Logo } from "../../components/Logo.jsx";

export function Login({ onDone }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [askCode, setAskCode] = useState(false);
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const userBox = useRef(null);
  const passBox = useRef(null);
  /* Enter merge oriunde: in Utilizator trece la Parola, in Parola intra. Campul gol primeste focusul si un mesaj clar
     (fara bula browserului, care in unele ferestre nu se vede). Valorile se citesc din campuri, ca sa prinda si
     parola completata singura de browser. */
  const pressed = useRef(false);
  const submit = async (event) => {
    event?.preventDefault?.();
    if (busy) return;
    const user = (userBox.current?.value ?? username).trim();
    const pass = passBox.current?.value ?? password;
    if (!askCode) {
      if (!user) { setError("Scrie utilizatorul."); userBox.current?.focus(); return; }
      if (!pass) {
        if (document.activeElement === userBox.current) { setError(""); passBox.current?.focus(); return; }
        setError("Scrie parola."); passBox.current?.focus(); return;
      }
    } else if (code.length < 6) { setError("Scrie codul de 6 cifre."); return; }
    setBusy(true);
    setError("");
    try {
      const data = await login(user, pass, askCode ? code : undefined);
      if (data.need_code) {
        setAskCode(true);
        setBusy(false);
        return;
      }
      onDone();
    } catch (e) {
      setError(e.message);
      setCode("");
      setBusy(false);
    }
  };
  /* Enter se prinde si de mana, nu doar prin trimiterea formularului de catre browser: pe unele calculatoare (lista
     de parole salvate deschisa, extensii, ferestre de aplicatie) trimiterea singura nu porneste. Daca apasarea a fost
     inghitita de lista browserului, ridicarea tastei o face. */
  const isEnter = (event) => event.key === "Enter" || event.keyCode === 13;
  const onKeyDown = (event) => {
    if (!isEnter(event) || event.target.tagName === "BUTTON") return;
    event.preventDefault();
    pressed.current = true;
    submit();
  };
  const onKeyUp = (event) => {
    if (!isEnter(event) || event.target.tagName === "BUTTON") return;
    if (!pressed.current) submit();
    pressed.current = false;
  };
  const Toggle = visible ? EyeOff : Eye;
  return (
    <main className="login">
      <form onSubmit={submit} onKeyDown={onKeyDown} onKeyUp={onKeyUp} className="login-card" noValidate>
        <Logo size={56} className="login-logo" />
        {askCode ? (
          <>
            <div>
              <h1>Codul din telefon</h1>
              <p className="muted">Deschide aplicația de autentificare și scrie codul de 6 cifre pentru DM.</p>
            </div>
            <label>Cod<input className="code-input" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              inputMode="numeric" autoComplete="one-time-code" autoFocus required minLength={6} /></label>
          </>
        ) : (
          <>
            <div>
              <h1>Intră în cont</h1>
              <p className="muted">Folosește utilizatorul primit de la administrator.</p>
            </div>
            <label>Utilizator<input ref={userBox} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus required /></label>
            <label>Parolă
              <span className="password">
                <input ref={passBox} type={visible ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
                <button type="button" className="reveal" aria-label={visible ? "Ascunde parola" : "Arată parola"} title={visible ? "Ascunde parola" : "Arată parola"} onClick={() => setVisible(!visible)}>
                  <Toggle size={18} aria-hidden="true" />
                </button>
              </span>
            </label>
          </>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? "Se verifică…" : askCode ? <><ShieldCheck size={18} aria-hidden="true" /> Confirmă</> : "Intră"}</button>
        {askCode && <button type="button" className="link" onClick={() => { setAskCode(false); setCode(""); setError(""); }}>Înapoi la parolă</button>}
      </form>
      <p className="credit">Proiect realizat de Dicusară Marius</p>
    </main>
  );
}
