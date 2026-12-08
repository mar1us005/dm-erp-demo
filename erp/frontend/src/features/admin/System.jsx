import React, { useEffect, useRef, useState } from "react";
import { CloudUpload, RefreshCw } from "lucide-react";
import { useList } from "../../hooks/useList.js";
import { request, upload } from "../../lib/api.js";
import { bytes, when } from "../../lib/device.js";
import { copyText } from "../../lib/tableMenu.js";
import { confirmAction } from "../../components/Confirm.jsx";

const STATES = {
  idle: "Nu există o actualizare în lucru.",
  queued: "Pachetul este verificat și așteaptă instalarea.",
  installing: "Se instalează.",
  done: "Actualizarea s-a încheiat.",
  failed: "Actualizarea nu a reușit. Versiunea veche a rămas activă.",
};

function Update({ state, onChange }) {
  const [files, setFiles] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const timer = useRef(null);
  const working = ["queued", "installing"].includes(state.state);
  useEffect(() => {
    if (!working) return undefined;
    timer.current = setInterval(() => request("/api/system/update/").then(onChange).catch(() => { /* aplicatia reporneste */ }), 5000);
    return () => clearInterval(timer.current);
  }, [working, onChange]);
  const send = async (event) => {
    event.preventDefault();
    const pack = files.find((f) => f.name.endsWith(".zip"));
    const signature = files.find((f) => f.name.endsWith(".sig"));
    if (pack && signature && !(await confirmAction({
      title: "Instalezi actualizarea?", message: `Se instalează ${pack.name}. Aplicația repornește și utilizatorii conectați pierd câteva secunde de lucru.`, confirm: "Instalează",
    }))) return;
    if (!pack || !signature) {
      setError("Alege ambele fișiere: pachetul .zip și semnătura .zip.sig de lângă el.");
      return;
    }
    const form = new FormData();
    form.append("package", pack);
    form.append("signature", signature);
    setBusy(true);
    setError("");
    try {
      onChange(await upload("/api/system/update/", form));
      setFiles([]);
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  return (
    <section className="tile">
      <header className="card-head"><h2>Actualizare</h2><span className="muted">Versiunea activă: {state.current || "dezvoltare"}</span></header>
      <p className={state.state === "failed" ? "error" : state.state === "done" ? "notice" : "muted"} role="status">
        {state.message || STATES[state.state] || STATES.idle}{working && " Pagina se actualizează singură."}
      </p>
      {state.time && <p className="muted">Ultima schimbare: {when(state.time)}</p>}
      {state.state === "done" && <button className="fit" onClick={() => window.location.reload()}><RefreshCw size={16} aria-hidden="true" /> Încarcă versiunea nouă</button>}
      {!state.enabled ? <p className="muted">Actualizarea din interfață merge doar pe serverul instalat.</p> : (
        <form className="row-form" onSubmit={send}>
          <label>Pachetul și semnătura
            <input type="file" multiple accept=".zip,.sig" onChange={(e) => setFiles([...e.target.files])} disabled={working} />
          </label>
          <button className="primary" disabled={busy || working}><CloudUpload size={17} aria-hidden="true" /> {busy ? "Se încarcă…" : "Instalează"}</button>
        </form>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <p className="muted small">Serverul instalează doar pachete semnate cu cheia ta de publicare. Înainte face o copie a bazei, iar dacă versiunea nouă nu pornește, revine singur la cea veche.</p>
    </section>
  );
}

/* Fluxul pentru magazinul online: adresa secreta cu cod, denumire, stoc liber si pret Retail. */
function SiteFeed() {
  const [feed, setFeed] = useState(null);
  const [copied, setCopied] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { request("/api/feed/settings/").then(setFeed).catch((e) => setError(e.message)); }, []);
  const switchFeed = async (enabled) => {
    if (!enabled && !(await confirmAction({ title: "Oprești fluxul pentru site?", message: "Site-ul nu va mai primi stocuri și prețuri până îl pornești din nou.", confirm: "Oprește", danger: true }))) return;
    try {
      setFeed(await request("/api/feed/settings/", { method: "PATCH", body: { enabled } }));
    } catch (e) {
      setError(e.message);
    }
  };
  const renew = async () => {
    if (!(await confirmAction({
      title: "Generezi o adresă nouă?", message: "Adresa veche nu va mai merge. Site-ul trebuie configurat cu adresa nouă.", confirm: "Generează", danger: true,
    }))) return;
    try {
      setFeed(await request("/api/feed/settings/", { method: "POST" }));
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <section className="tile">
      <header className="card-head">
        <h2>Flux pentru site</h2>
        {feed && <label className="check"><input type="checkbox" checked={feed.enabled} onChange={(e) => switchFeed(e.target.checked)} />{feed.enabled ? `Pornit · ${feed.products} produse` : "Oprit"}</label>}
      </header>
      <p className="muted">Cod, denumire, stoc liber și prețul Retail.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {feed && (
        <ul className="feed-rows">
          {[["JSON", feed.url], ["CSV", feed.csv]].map(([kind, address]) => (
            <li key={kind}>
              <span>{kind}</span>
              <input readOnly value={address} onFocus={(e) => e.target.select()} aria-label={`Adresa ${kind}`} />
              <button type="button" onClick={() => { copyText(address); setCopied(kind); }}>{copied === kind ? "Copiată" : "Copiază"}</button>
              <a className="button-link" href={address} target="_blank" rel="noreferrer">Deschide</a>
            </li>
          ))}
        </ul>
      )}
      <button type="button" onClick={renew}>Reînnoiește cheia</button>
    </section>
  );
}

export function System() {
  const { rows: status, error, reload } = useList("/api/system/status/");
  const [update, setUpdate] = useState(null);
  const state = update ?? status.update;
  return (
    <section className="content scrolling system">
      <header className="card-head"><h2>Server și actualizare</h2><button className="ghost" onClick={reload}><RefreshCw size={14} aria-hidden="true" /> Reîmprospătează</button></header>
      {error && <p className="error" role="alert">{error}</p>}
      {status.version !== undefined && (
        <div className="home-cards">
          <section className="tile">
            <h2>Aplicația</h2>
            <ul className="rows">
              <li><span>Versiune</span><b>{status.version || "dezvoltare"}</b></li>
              <li><span>Baza de date</span><b>{status.database === "postgresql" ? "PostgreSQL" : status.database}, {bytes(status.database_size)}</b></li>
              <li><span>Dispozitive conectate</span><b>{status.sessions}</b></li>
              <li><span>Parole greșite, ultimele 24 de ore</span><b>{status.failed_logins_24h}</b></li>
            </ul>
          </section>
          <section className="tile">
            <h2>Discuri</h2>
            {status.disks.map((disk) => {
              const used = 1 - disk.free / disk.total;
              return (
                <div key={disk.path} className="disk">
                  <div className="card-head"><span>{disk.path}</span><span className="muted">{bytes(disk.free)} libere din {bytes(disk.total)}</span></div>
                  <div className="meter"><span style={{ width: `${Math.round(used * 100)}%` }} className={used > 0.9 ? "full" : ""} /></div>
                </div>
              );
            })}
          </section>
        </div>
      )}
      {state && <Update state={state} onChange={setUpdate} />}
      <SiteFeed />
    </section>
  );
}
