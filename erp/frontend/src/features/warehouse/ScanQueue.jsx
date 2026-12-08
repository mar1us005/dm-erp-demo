import React, { useEffect, useMemo, useRef, useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { cleanSerial, parseSerials, sameStyle } from "../../lib/format.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { checkSerials, serialLines } from "../documents/serialChecks.js";
import { shownDate as day } from "../../lib/dateText.js";


/**
 * Ecranul depozitarului: documentele trimise la depozit. Se scaneaza seriile fiecarui rand si se confirma.
 * Nu arata preturi, costuri sau solduri. Scanerul scrie in campul de sus si apasa Enter.
 */
export function ScanQueue() {
  const list = useList("/api/warehouse/queue/");
  const docs = list.rows;
  const [docId, setDocId] = useState(null);
  const [lineId, setLineId] = useState(null);
  const [texts, setTexts] = useState({});
  const [code, setCode] = useState("");
  const [known, setKnown] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const scanBox = useRef(null);

  const doc = docs.find((d) => d.id === docId) ?? docs[0] ?? null;
  const tracked = useMemo(() => (doc ? doc.lines.filter((l) => l.tracks_serials) : []), [doc]);
  const line = tracked.find((l) => l.id === lineId) ?? tracked[0] ?? null;
  const textOf = (l) => texts[l.id] ?? l.serials.join("\n");
  const currentDoc = doc?.id ?? null;
  // La schimbarea documentului se pleaca de la ce e salvat pe server.
  useEffect(() => { setTexts({}); setLineId(null); setKnown(null); setError(""); }, [currentDoc]);

  const text = line ? textOf(line) : "";
  const lineProduct = line?.product ?? null;
  const isReceipt = doc?.doc_type === "receipt";
  useEffect(() => {
    const numbers = parseSerials(text);
    if (!isReceipt || !lineProduct || !numbers.length) { setKnown(null); return undefined; }
    const timer = setTimeout(() => {
      request("/api/serials/check/", { method: "POST", body: { product: lineProduct, numbers, document: currentDoc } }).then(setKnown).catch(() => setKnown(null));
    }, 450);
    return () => clearTimeout(timer);
  }, [isReceipt, lineProduct, text, currentDoc]);

  if (!doc) {
    return (
      <section className="scan-queue empty">
        <h2>De scanat</h2>
        <p className="muted">Niciun document nu așteaptă la depozit.</p>
        <button type="button" onClick={list.reload}>Verifică din nou</button>
      </section>
    );
  }

  const others = (current) => tracked.flatMap((l) => (l.id === current.id ? [] : parseSerials(textOf(l))));
  const stateOf = (l) => checkSerials({ text: textOf(l), qty: l.qty, others: others(l), product: l });
  const check = line ? checkSerials({ text, qty: line.qty, others: others(line), product: line, known: isReceipt ? known : null }) : null;
  const ready = tracked.every((l) => { const s = stateOf(l); return s.count === Number(l.qty) && s.state !== "error"; });
  const body = () => ({ lines: tracked.map((l) => ({ id: l.id, serials: parseSerials(textOf(l)) })) });
  const guarded = (work) => async () => {
    setError("");
    setNotice("");
    try { await work(); } catch (e) { setError(e.message); }
  };
  const save = guarded(async () => {
    await request(`/api/warehouse/queue/${doc.id}/scan/`, { method: "POST", body: body() });
    setTexts({});
    list.reload();
    setNotice("Seriile au fost salvate.");
  });
  const finish = guarded(async () => {
    if (!(await confirmAction({ title: "Ai terminat scanarea?", message: "Documentul pleacă înapoi la operator, care îl înregistrează.", confirm: "Am terminat" }))) return;
    await request(`/api/warehouse/queue/${doc.id}/confirm/`, { method: "POST", body: body() });
    setTexts({});
    setDocId(null);
    list.reload();
    setNotice("Documentul a fost trimis înapoi la operator.");
  });
  /* Scanerul: codul unui produs din document alege randul; orice altceva este o serie pentru randul ales. */
  const scan = async (event) => {
    event.preventDefault();
    const value = cleanSerial(code);
    setCode("");
    setError("");
    if (!value) return;
    const target = tracked.find((l) => [l.code, l.barcode].filter(Boolean).some((c) => c.toLowerCase() === value.toLowerCase()));
    if (target) { setLineId(target.id); return; }
    if (!line) { setError("Documentul nu are produse cu serii."); return; }
    const numbers = parseSerials(text);
    if (numbers.some((n) => n.toLowerCase() === value.toLowerCase())) { setError(`Seria ${value} este deja scanată.`); return; }
    if (numbers.length >= Number(line.qty)) { setError(`${line.name} are deja toate seriile. Scanează codul următorului produs.`); return; }
    // Seria care nu seamana cu prima scanata pe rand e de obicei alt cod de pe cutie: omul confirma inainte sa intre.
    if (numbers.length && !sameStyle(numbers[0], value)) {
      const ask = { title: "Seria arată altfel", message: `${value} nu seamănă cu prima serie scanată la ${line.name} (${numbers[0]}).`, confirm: "Adaugă oricum" };
      if (!(await confirmAction(ask))) { scanBox.current?.focus(); return; }
    }
    const next = [...numbers, value];
    setTexts({ ...texts, [line.id]: next.join("\n") });
    // Randul plin trece singur la urmatorul produs care mai are de scanat.
    if (next.length >= Number(line.qty)) {
      const waiting = tracked.find((l) => l.id !== line.id && parseSerials(textOf(l)).length < Number(l.qty));
      if (waiting) setLineId(waiting.id);
    }
    scanBox.current?.focus();
  };

  return (
    <section className="scan-queue">
      <aside className="scan-docs" aria-label="Documente la depozit">
        <h2>De scanat <span className="muted">{docs.length}</span></h2>
        <ul>
          {docs.map((d) => (
            <li key={d.id}>
              <button type="button" className={d.id === doc.id ? "active" : ""} onClick={() => setDocId(d.id)}>
                <strong>{d.title}</strong>
                <span>{d.partner_name || "—"}</span>
                <span className="muted">{day(d.date)} · {d.lines.length} {d.lines.length === 1 ? "rând" : "rânduri"}</span>
              </button>
            </li>
          ))}
        </ul>
        <button type="button" className="link" onClick={list.reload}>Reîncarcă lista</button>
      </aside>

      <div className="scan-main">
        <header>
          <div>
            <h2>{doc.title} <span className="muted">{doc.partner_name}</span></h2>
            <p className="muted">{day(doc.date)} · {doc.warehouse_name}{doc.note ? ` · ${doc.note}` : ""}</p>
          </div>
          <form onSubmit={scan} className="scan-box">
            <input ref={scanBox} autoFocus aria-label="Scanează" placeholder="Scanează seria sau codul produsului" value={code} onChange={(e) => setCode(e.target.value)} />
          </form>
        </header>
        {error && <p className="error" role="alert">{error}</p>}
        {notice && <p className="notice" role="status">{notice}</p>}
        <div className="scan-body">
          <div className="scroll">
            <table>
              <thead><tr><th>Cod</th><th>Produs</th><th className="num">Cantitate</th><th>UM</th><th className="num">Serii</th></tr></thead>
              <tbody>
                {doc.lines.map((l) => {
                  const state = l.tracks_serials ? stateOf(l) : null;
                  return (
                    <tr key={l.id} className={line?.id === l.id ? "picked" : ""} onClick={() => l.tracks_serials && setLineId(l.id)}>
                      <td className="code">{l.code}</td><td>{l.name}</td><td className="num">{Number(l.qty)}</td><td>{l.unit}</td>
                      <td className={`num serial-state s-${state?.state ?? "none"}`}>{state ? `${state.count} / ${Number(l.qty)}` : "fără serii"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {line && (
            <aside className="serial-panel">
              <h3>{line.name}</h3>
              <p className={`serial-count s-${check.state}`}>{check.count} din {Number(line.qty)}{check.state === "ok" ? " · în regulă" : ""}</p>
              <textarea aria-label="Serii" placeholder="O serie pe rând" value={text} onChange={(e) => setTexts({ ...texts, [line.id]: serialLines(e.target.value) })} />
              {check.issues.length > 0 && (
                <ul className="serial-issues" aria-label="Verificarea seriilor">
                  {check.issues.map((issue) => <li key={issue.text} className={`i-${issue.level}`}>{issue.text}</li>)}
                </ul>
              )}
            </aside>
          )}
        </div>
        <footer>
          <button type="button" onClick={save}>Salvează</button>
          <button type="button" className="primary" onClick={finish} disabled={!ready} title={ready ? "" : "Mai sunt rânduri fără toate seriile sau cu serii greșite"}>Am terminat scanarea</button>
        </footer>
      </div>
    </section>
  );
}
