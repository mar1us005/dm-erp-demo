import React, { useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { Dialog } from "../../components/Dialog.jsx";

const TITLES = { choose: (base) => `Treci pe „${base.name}”?`, remove: (base) => `Scoți „${base.name}” din listă?`, add: () => "Bază 1C nouă" };
const CONFIRM = { choose: "Schimbă baza", remove: "Scoate din listă", add: "Adaugă baza" };

/* Baza 1C cu care lucreaza agentul. Orice schimbare cere parola administratorului si intra in jurnal. */
export function OneCBase() {
  const { rows: loaded, error, setError } = useList("/api/system/onec-base/");
  const [saved, setSaved] = useState(null);
  const [ask, setAsk] = useState(null);
  const [notice, setNotice] = useState("");
  const info = saved ?? loaded;
  const bases = info.bases ?? [];
  const submit = async (event) => {
    event.preventDefault();
    const { action, base, name, path, password } = ask;
    const body = action === "add" ? { action, name, path, password } : { action: action === "remove" ? "remove" : undefined, path: base.path, password };
    try {
      const answer = await request("/api/system/onec-base/", { method: "POST", body });
      setSaved(answer);
      setError("");
      setNotice(action === "choose" ? `Agentul lucrează de acum cu „${answer.name}”.` : action === "add" ? "Baza a fost adăugată." : "Baza a fost scoasă din listă.");
      setAsk(null);
    } catch (e) {
      setAsk({ ...ask, password: "", error: e.message });
    }
  };
  return (
    <section className="content">
      <header className="card-head">
        <h2>Baza 1C</h2>
        <button type="button" className="primary" onClick={() => setAsk({ action: "add", name: "", path: "", password: "" })}>Bază nouă</button>
      </header>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {info.busy && <p className="error">Agentul are o cerere în lucru. Baza se poate schimba după ce termină.</p>}
      {info.bases && !bases.length && <p className="muted">Nicio bază încă. Adaugă dosarul bazei 1C de pe server.</p>}
      {bases.length > 0 && (
        <div className="scroll">
          <table>
            <thead><tr><th>Baza</th><th>Dosarul de pe server</th><th>Stare</th><th></th></tr></thead>
            <tbody>
              {bases.map((base) => (
                <tr key={base.path} onDoubleClick={() => !base.current && !info.busy && setAsk({ action: "choose", base, password: "" })}>
                  <td>{base.name === base.path ? "Baza din setările serverului" : base.name}</td>
                  <td>{base.path}</td>
                  <td>{base.current ? <span className="pill-state good">în lucru</span> : <span className="muted">—</span>}</td>
                  <td className="actions-cell">
                    {!base.current && <button className="ghost" disabled={info.busy} onClick={() => setAsk({ action: "choose", base, password: "" })}>Treci pe această bază</button>}
                    {base.custom && !base.current && <button className="ghost danger" onClick={() => setAsk({ action: "remove", base, password: "" })}>Scoate</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {ask && (
        <Dialog
          title={TITLES[ask.action](ask.base)}
          subtitle={ask.action === "choose" ? `Tot ce trimite DM în 1C de acum înainte se scrie în ${ask.base.path}.` : ask.action === "add" ? "Dosarul trebuie să existe pe server și să fie o bază 1C 7.7." : ""}
          size="small"
          dirty={Boolean(ask.password || ask.name || ask.path)}
          onClose={() => setAsk(null)}
          footer={<><button type="button" onClick={() => setAsk(null)}>Anulează</button><button className={ask.action === "remove" ? "danger" : "primary"} form="base-form" disabled={!ask.password}>{CONFIRM[ask.action]}</button></>}
        >
          {ask.error && <p className="error" role="alert">{ask.error}</p>}
          <form id="base-form" className="stack" onSubmit={submit}>
            {ask.action === "add" && (
              <>
                <label>Denumire<input data-autofocus required maxLength={40} placeholder="Baza activă" value={ask.name} onChange={(e) => setAsk({ ...ask, name: e.target.value })} /></label>
                <label>Dosarul de pe server<input required placeholder="D:\1C\Baza" value={ask.path} onChange={(e) => setAsk({ ...ask, path: e.target.value })} /></label>
              </>
            )}
            <label>Parola ta de administrator
              <input data-autofocus={ask.action !== "add" || undefined} type="password" autoComplete="current-password" value={ask.password} onChange={(e) => setAsk({ ...ask, password: e.target.value })} />
            </label>
          </form>
        </Dialog>
      )}
    </section>
  );
}
