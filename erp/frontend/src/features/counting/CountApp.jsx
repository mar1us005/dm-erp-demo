import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { request } from "../../lib/api.js";
import { CountProduct } from "./CountProduct.jsx";
import { CountSession } from "./CountSession.jsx";
import { progressText } from "./countRules.js";
import { signal, useLive } from "./countTools.js";

/**
 * Numaratoarea de inventar. Deschizi o inventariere si esti direct in nomenclator: alegi produsul din grupe sau il
 * scanezi, ii scanezi seriile, apesi „Finalizează” si te intorci in acelasi loc. Fila „Scanate” arata ce s-a numarat.
 * Fiecare scanare e salvata pe server, iar ecranul se improspateaza singur, deci se poate numara de pe mai multe
 * aparate deodata. `wide` = fereastra lata de pe calculator: nomenclatorul si produsul stau alaturi.
 */
export function CountApp({ me, onOpenDocument, wide = false }) {
  const [sessions, setSessions] = useState(null);
  const [session, setSession] = useState(null);
  const [detail, setDetail] = useState(null);
  const [view, setView] = useState({ tab: "browse", group: null });
  const [version, setVersion] = useState(0);
  const [error, setError] = useState("");
  const [flash, setFlash] = useState(null);
  const [hint, setHint] = useState(null);
  const root = useRef(null);
  const scroll = useRef(0);
  const isAdmin = me?.role === "admin";
  const canStart = isAdmin || me?.role === "operator";
  const sessionId = session?.id ?? null;
  const openId = detail?.product ?? null;

  const fail = (e) => { setError(e.message); signal(false); };
  const say = (text) => { setFlash(text); setTimeout(() => setFlash(null), 1600); };
  const loadSessions = useCallback(() => request("/api/counts/").then(setSessions).catch((e) => setError(e.message)), []);
  const loadSession = useCallback((id) => request(`/api/counts/${id}/`).then(setSession).catch((e) => setError(e.message)), []);
  useEffect(() => { loadSessions(); }, [loadSessions]);

  /* Listele (nomenclatorul si „Scanate”) se reincarca; produsul deschis ramane cum este. */
  const refreshLists = useCallback(() => {
    if (sessionId) loadSession(sessionId);
    setVersion((v) => v + 1);
  }, [sessionId, loadSession]);

  /* Cineva a schimbat ceva, de pe acest aparat sau de pe altul: se reincarca tot ce e pe ecran. */
  useLive(sessionId, session?.stamp, () => {
    refreshLists();
    if (openId) request(`/api/counts/${sessionId}/products/${openId}/`).then(setDetail).catch(() => {});
  });

  const scroller = () => root.current?.closest(".count-window") ?? document.scrollingElement;
  /* Pe ecranul ingust produsul ia locul listei: la intoarcere lista e in acelasi loc. */
  useLayoutEffect(() => {
    const box = scroller();
    if (wide || !box) return;
    box.scrollTop = openId ? 0 : scroll.current;
  }, [openId, wide]);

  const openSession = (id) => { setError(""); setDetail(null); setView({ tab: "browse", group: null }); loadSession(id); };
  const backToSessions = () => { setSession(null); setDetail(null); setError(""); loadSessions(); };
  const backToSession = () => { setDetail(null); setError(""); setHint(null); refreshLists(); };
  const openProduct = (id) => {
    setError("");
    setHint(null);
    if (!openId) scroll.current = scroller()?.scrollTop ?? 0;
    return request(`/api/counts/${session.id}/products/${id}/`).then(setDetail).catch(fail);
  };
  /* O actiune pe produsul deschis; raspunsul este starea lui noua. */
  const act = async (body, { quiet = false } = {}) => {
    setError("");
    setHint(null);
    try {
      const { switch: other, found, odd, ...next } = await request(`/api/counts/${session.id}/products/${detail.product}/`, { method: "POST", body });
      if (other) {
        // S-a scanat codul altui produs: se trece la el, fara pasi in plus.
        await openProduct(other);
        signal(true);
        say("Alt produs scanat: l-am deschis");
        return null;
      }
      setDetail(next);
      // Seria e deja la alt produs, sau nu seamana cu prima scanata aici: ecranul spune si lasa omul sa hotarasca.
      if (found || odd) { setHint(found ? { found } : { odd }); signal(false); return null; }
      if (!quiet) signal(true);
      if (wide) refreshLists();
      return next;
    } catch (e) {
      fail(e);
      return null;
    }
  };

  if (!session) {
    return <Sessions sessions={sessions} canStart={canStart} error={error} onOpen={openSession} onCreated={(created) => { setSessions(null); openSession(created.id); }} onError={setError} />;
  }
  return (
    <div ref={root} className={`count-app${wide ? " is-wide" : ""}`}>
      <div className="count-pane" hidden={!wide && Boolean(detail)}>
        <CountSession
          session={session} isAdmin={isAdmin} wide={wide} view={view} setView={setView} version={version}
          error={detail ? "" : error} activeProduct={openId} scanHere={!detail || (wide && !detail.tracks_serials)}
          onBack={backToSessions} onOpenProduct={openProduct} onError={setError} onChanged={refreshLists} onOpenDocument={onOpenDocument}
        />
      </div>
      {detail ? (
        <div className="count-pane">
          <CountProduct
            key={detail.product} root={root} session={session} detail={detail} error={error} flash={flash} hint={hint} act={act}
            onBack={backToSession} onFlash={say} onOpenProduct={openProduct}
            onEdited={() => { openProduct(detail.product); refreshLists(); }}
          />
        </div>
      ) : wide && <div className="count-pane count-empty"><p className="muted">Alege un produs din nomenclator sau scanează-i codul.</p></div>}
    </div>
  );
}

function Sessions({ sessions, canStart, error, onOpen, onCreated, onError }) {
  const [creating, setCreating] = useState(false);
  const [warehouses, setWarehouses] = useState([]);
  const [form, setForm] = useState({ title: "", warehouse: "" });
  const start = () => {
    setCreating(true);
    request("/api/warehouses/").then((rows) => {
      const real = rows.filter((w) => w.kind !== "onec");
      setWarehouses(real);
      setForm((f) => ({ ...f, warehouse: f.warehouse || (real.find((w) => w.is_default) ?? real[0])?.id || "" }));
    }).catch((e) => onError(e.message));
  };
  const create = async (event) => {
    event.preventDefault();
    try {
      onCreated(await request("/api/counts/", { method: "POST", body: form }));
    } catch (e) {
      onError(e.message);
    }
  };
  return (
    <section className="count">
      {/* Titlul se vede deja ca fila (scaner) sau ca titlu de fereastra; aici ramane doar pentru cititorul de ecran. */}
      <h1 className="sr-only">Inventariere</h1>
      {error && <p className="count-error" role="alert">{error}</p>}
      {creating ? (
        <form className="count-card" onSubmit={create}>
          <label>Denumirea<input autoFocus placeholder="de exemplu Inventar noiembrie" value={form.title} maxLength={120} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
          <label>Depozitul
            <select value={form.warehouse} onChange={(e) => setForm({ ...form, warehouse: e.target.value })} required>
              {warehouses.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
          </label>
          <button className="primary big">Începe inventarierea</button>
          <button type="button" className="big" onClick={() => setCreating(false)}>Renunță</button>
        </form>
      ) : canStart && <button type="button" className="primary big" onClick={start}>Inventariere nouă</button>}
      <ul className="count-list">
        {(sessions ?? []).map((s) => (
          <li key={s.id}>
            <button type="button" onClick={() => onOpen(s.id)}>
              <strong>{s.title}</strong>
              <span>{s.warehouse_name} · {s.status === "open" ? "în numărare" : "închisă"}</span>
              <span className="muted">{progressText(s)}</span>
            </button>
          </li>
        ))}
      </ul>
      {sessions && !sessions.length && <p className="muted">Nicio inventariere pornită.{canStart ? "" : " O pornește administratorul sau operatorul."}</p>}
    </section>
  );
}
