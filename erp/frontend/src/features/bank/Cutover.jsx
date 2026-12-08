import { DateInput } from "../../components/DateInput.jsx";
import React, { useCallback, useEffect, useState } from "react";
import { confirmAction } from "../../components/Confirm.jsx";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { dayOrDash as day } from "../../lib/dateText.js";

const amount = (value) => (value == null ? "—" : money(value));
const firstOfMonth = () => `${new Date().toISOString().slice(0, 8)}01`;

/** Ce mai e de facut la trecere, intr-o propozitie. */
export function cutoverSummary(data) {
  if (!data?.day) return "Banca se ține încă în 1C. Alege ziua de la care trece în DM.";
  const parts = [`Banca se ține în DM din ${day(data.day)}.`];
  if (data.drafts) parts.push(`${data.drafts} solduri inițiale așteaptă să fie înregistrate.`);
  else if (data.posted) parts.push(`${data.posted} solduri inițiale sunt înregistrate.`);
  return parts.join(" ");
}

/** Randurile pentru care trecerea ar pregati un sold initial: fara cele deja inregistrate si fara cele zero. */
export function toPrepare(rows) {
  return rows.filter((row) => !row.done && row.opening != null && Number(row.opening) !== 0);
}

/* Trecerea băncii pe DM: ziua de trecere și soldurile inițiale din 1C, pentru conturi și parteneri. */
export function Cutover() {
  const refs = useRefs();
  const company = refs.companies[0]?.id;
  const [asked, setAsked] = useState("");
  const [source, setSource] = useState("onec");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (when = asked, from = source) => {
    if (!company) return;
    try {
      const query = new URLSearchParams({ company, source: from });
      if (when) query.set("day", when);
      const result = await request(`/api/bank/cutover/?${query}`);
      setData(result);
      setAsked(String(result.day ?? when ?? result.asked).slice(0, 10));
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, [company, asked, source]);
  useEffect(() => { load(asked || undefined); /* doar la deschidere */ }, [company]);  

  const act = async (work) => {
    setBusy(true);
    setNotice("");
    try {
      await work();
      refs.bump();
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const prepare = async (fresh = false) => {
    if (!(await confirmAction({
      title: `Banca trece în DM din ${day(asked)}?`,
      message: fresh
        ? "Toate soldurile inițiale, și cele deja înregistrate, se șterg și se iau din nou din 1C. Ce a înregistrat DM din extrase înainte de această zi se scoate: acele zile rămân în 1C."
        : "Zilele dinainte rămân în 1C: nu se mai trimit, iar ce a înregistrat DM din extrase înainte de această zi se scoate. Soldurile inițiale se pregătesc în ciornă; le verifici și apoi le înregistrezi.",
      confirm: fresh ? "Șterge și ia din nou din 1C" : "Pregătește soldurile", danger: fresh,
    }))) return;
    await act(async () => {
      const result = await request("/api/bank/cutover/", { method: "POST", body: { company, day: asked, source, fresh } });
      setNotice(`Solduri pregătite în ciornă: conturi ${result.created.accounts}, parteneri ${result.created.partners}. Le găsești în Jurnale → Sold inițial.`);
    });
  };
  const post = () => act(async () => {
    const result = await request("/api/bank/cutover/post/", { method: "POST", body: { company } });
    setNotice(`Înregistrate: ${result.done}.${result.errors.length ? ` Nu au mers: ${result.errors.join(" · ")}` : ""}`);
  });

  if (!data) return <section className="content full">{error && <p className="error" role="alert">{error}</p>}</section>;
  const accounts = toPrepare(data.accounts);
  const partners = toPrepare(data.partners);
  const waiting = data.drafts ? "în ciornă" : "de pregătit";
  const differ = data.accounts.filter((row) => row.differs && !row.done).length;
  return (
    <section className="content full scrolling cutover">
      <p className={data.day ? "notice" : "muted"}>{cutoverSummary(data)}</p>
      <div className="tools">
        <label className="row">Ziua de trecere
          <DateInput value={asked} max={new Date().toISOString().slice(0, 10)} onChange={(e) => { setAsked(e.target.value); load(e.target.value); }} />
        </label>
        {!asked && <button type="button" onClick={() => { setAsked(firstOfMonth()); load(firstOfMonth()); }}>Întâi ale lunii</button>}
        <div className="toggles" role="group" aria-label="Soldul conturilor se ia din">
          <button type="button" className="toggle" aria-pressed={source === "onec"} onClick={() => { setSource("onec"); load(asked, "onec"); }}>Soldul din 1C</button>
          <button type="button" className="toggle" aria-pressed={source === "bank"} onClick={() => { setSource("bank"); load(asked, "bank"); }}>Soldul din bancă</button>
        </div>
        <button type="button" className="primary" disabled={busy || !asked || !(accounts.length + partners.length)} onClick={() => prepare(false)}>
          Pregătește soldurile inițiale
        </button>
        <button type="button" disabled={busy || !asked || !(data.posted + data.drafts)} onClick={() => prepare(true)} title="Șterge toate soldurile inițiale și le ia din nou din 1C">
          Ia totul din nou din 1C
        </button>
        <button type="button" disabled={busy || !data.drafts} onClick={post}>Înregistrează soldurile{data.drafts ? ` (${data.drafts})` : ""}</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {differ > 0 && (
        <p className="error" role="alert">
          La {differ} {differ === 1 ? "cont" : "conturi"} soldul din 1C diferă de cel din bancă la ziua aleasă. Lămurește diferența cu contabilul înainte de a înregistra.
        </p>
      )}

      <h2>Conturile bancare la {day(asked)}</h2>
      <div className="scroll">
        <table>
          <thead><tr><th>Cont</th><th>Valută</th><th className="num">Sold 1C</th><th className="num">Sold bancă</th><th className="num" title="Ce rămâne în DM înaintea zilei, în afara extraselor">Rămâne în DM</th><th className="num">Sold inițial</th><th>Stare</th></tr></thead>
          <tbody>
            {data.accounts.map((row) => (
              <tr key={row.account}>
                <td><strong>{row.name}</strong><div className="muted small">{row.iban}</div></td>
                <td>{row.currency}</td>
                <td className="num">{amount(row.onec)}</td>
                <td className="num">{amount(row.bank)}</td>
                <td className="num">{amount(row.dm)}</td>
                <td className="num"><strong>{amount(row.opening)}</strong></td>
                <td>
                  {row.done ? <span className="state ok">înregistrat</span>
                    : row.differs ? <span className="state danger">1C diferă de bancă</span>
                      : row.opening == null ? <span className="state warn">fără sold citit</span> : <span className="state info">{waiting}</span>}
                </td>
              </tr>
            ))}
            {!data.accounts.length && <tr><td colSpan="7" className="muted">Niciun cont bancar. Extrage întâi extrasul din Jurnal.</td></tr>}
          </tbody>
        </table>
      </div>

      <h2>Datoriile partenerilor din 1C</h2>
      <p className="muted">
        Soldul din 1C (clienți 221 minus furnizori 521) este cel de la ultima citire{data.partners_read_at ? `, ${day(data.partners_read_at)}` : ""}.
        Soldul inițial aduce DM la același sold, pe contractul de bancă. Numerarul rămâne doar în DM.
      </p>
      <div className="scroll">
        <table>
          <thead><tr><th>Partener</th><th>Cod 1C</th><th className="num">Sold 1C</th><th className="num">Deja în DM</th><th className="num">Sold inițial</th><th>Stare</th></tr></thead>
          <tbody>
            {data.partners.filter((row) => row.done || Number(row.opening) !== 0).map((row) => (
              <tr key={row.partner}>
                <td>{row.name}</td>
                <td>{row.code_1c}</td>
                <td className="num">{amount(row.onec)}</td>
                <td className="num">{amount(row.dm)}</td>
                <td className="num"><strong>{amount(row.opening)}</strong></td>
                <td>{row.done ? <span className="state ok">înregistrat</span> : <span className="state info">{waiting}</span>}</td>
              </tr>
            ))}
            {!data.partners.some((row) => row.done || Number(row.opening) !== 0) && (
              <tr><td colSpan="6" className="muted">Nicio diferență față de 1C. Dacă lista e goală, citește întâi soldurile din 1C cu „Extrage extrasul”.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
