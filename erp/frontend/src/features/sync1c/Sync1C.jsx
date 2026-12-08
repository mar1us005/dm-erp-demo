import { useReport } from "../../components/Report.jsx";
import React, { useCallback, useEffect, useState } from "react";
import { request, requestHtml } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";
import { confirmAction } from "../../components/Confirm.jsx";

import { InvoiceDefaults } from "./InvoiceDefaults.jsx";
const SYNC_STATES = [["pending", "De trimis"], ["sent", "Trimise, fără răspuns"], ["confirmed", "Confirmate de 1C"], ["error", "Refuzate de 1C"]];

const SYNC_DIFFERENCE = { stock: "Stoc", partner: "Sold partener", account: "Sold cont", unknown: "Necunoscut în aplicație" };

function SyncResult({ job }) {
  const r = job.result;
  if (job.action === "import") {
    return (
      <>
        <p className="notice" role="status">Citit din 1C: {r.products} produse, {r.partners} parteneri, {r.warehouses} depozite.</p>
        {r.duplicates?.length > 0 && (
          <details className="notice">
            <summary>Parteneri cu același cod fiscal sau nume, păstrați separat: {r.duplicates.length}</summary>
            {r.duplicates.map((row) => <p key={row.code}>{row.code} {row.name} seamănă cu {row.kept_code} {row.kept_name}</p>)}
          </details>
        )}
      </>
    );
  }
  if (job.action === "sync") {
    // Sincronizarea nomenclatorului, pornita din lista de produse.
    return (
      <>
        <p className="notice" role="status">
          Nomenclator: citite din 1C {r.products_read ?? 0} produse, noi {r.new_products ?? 0}; trimise în 1C {r.products_sent ?? 0} produse și {r.partners_sent ?? 0} parteneri;
          solduri 1C {r.balances ?? 0}{r.partner_balances != null ? `, datorii parteneri ${r.partner_balances}` : ""}.
        </p>
        {r.conflicts > 0 && <p className="notice">Diferențe de ales în lista de produse: {r.conflicts}.</p>}
        {(r.errors ?? []).map((row, index) => <p key={index} className="error">{row.label}: {row.message}</p>)}
      </>
    );
  }
  return (
    <>
      <p className="notice" role="status">Trimis în 1C: {r.products ?? 0} produse, {r.partners ?? 0} parteneri, {r.documents ?? 0} documente.</p>
      {r.waiting?.length > 0 && <p className="notice">Așteaptă semnarea în e-Factura: {r.waiting.join(", ")}.</p>}
      {(r.warnings ?? []).map((text) => <p key={text} className="error">{text}</p>)}
      {(r.skipped ?? []).map((row) => <p key={row.number} className="notice">{row.number} nu a plecat: {row.reason}.</p>)}
    </>
  );
}

const KINDS = { product: "Produs", partner: "Partener", document: "Document", category: "Articol", group: "Grupă", contract: "Contract" };

export function Sync1C() {
  const refs = useRefs();
  const company = refs.companies[0]?.id;
  const [data, setData] = useState(null);
  const [waiting, setWaiting] = useState([]);
  const [skipped, setSkipped] = useState([]);
  const [differences, setDifferences] = useState(null);
  const [notice, setNotice] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    if (company) setData(await request(`/api/sync1c/summary/?company=${company}`));
  }, [company]);
  useEffect(() => { reload().catch((e) => setError(e.message)); }, [reload]);
  const jobState = data?.job?.state;
  const busy = jobState === "queued" || jobState === "running";
  useEffect(() => {
    if (!busy) return undefined;
    const timer = setInterval(() => reload().catch((e) => setError(e.message)), 3000);
    return () => clearInterval(timer);
  }, [busy, reload]);

  const attempt = async (work) => {
    try {
      setError("");
      setNotice("");
      await work();
      await reload();
    } catch (e) {
      setError(e.message);
    }
  };
  const download = async (id, number, format) => {
    const blob = new Blob([await requestHtml(`/api/sync1c/packages/${id}/download/`)], { type: "application/xml" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `${format === "efactura" ? "facturi-1c" : "pachet-1c"}-${number}.xml`;
    link.click();
    URL.revokeObjectURL(link.href);
  };
  const startJob = (action) => attempt(async () => {
    if (!(await confirmAction(action === "import"
      ? { title: "Preiei nomenclatorul din 1C?", message: "Produsele, partenerii, grupele și băncile din 1C se actualizează în DM.", confirm: "Preia din 1C" }
      : { title: "Sincronizezi cu 1C?", message: "Tot ce așteaptă se scrie în baza 1C activă.", confirm: "Sincronizează" }))) return;
    await request("/api/sync1c/jobs/", { method: "POST", body: { company, action } });
  });
  const prepare = () => attempt(async () => {
    const result = await request("/api/sync1c/collect/", { method: "POST", body: { company } });
    setWaiting(result.waiting);
    setNotice(`De trimis: ${result.pending}.`);
  });
  const build = () => attempt(async () => {
    const package1c = await request("/api/sync1c/package/", { method: "POST", body: { company } });
    await download(package1c.id, package1c.number);
    setNotice(`Pachetul ${package1c.number} a fost creat.`);
  });
  const invoices = () => attempt(async () => {
    const file = await request("/api/sync1c/efactura-file/", { method: "POST", body: { company } });
    await download(file.id, file.number, "efactura");
    setNotice(`Facturi în fișier: ${file.count}.`);
    setSkipped(file.skipped);
  });
  const loaded = (id) => attempt(async () => {
    if (!(await confirmAction({
      title: "Marchezi fișierul ca încărcat în 1C?", message: "Facturile din el se socotesc trimise și nu se mai pun în fișierele următoare.", confirm: "Marchează încărcat",
    }))) return;
    const result = await request(`/api/sync1c/packages/${id}/loaded/`, { method: "POST" });
    setNotice(`Confirmate ca încărcate în 1C: ${result.confirmed}.`);
  });
  const retry = (row) => attempt(async () => {
    const one = row?.id ? row : null;
    if (!one && !(await confirmAction({ title: "Trimiți din nou?", message: "Elementele refuzate de 1C se pun din nou la trimis.", confirm: "Trimite din nou" }))) return;
    const result = await request("/api/sync1c/retry/", { method: "POST", body: { company, ...(one ? { id: one.id } : {}) } });
    setNotice(`Puse din nou la trimis: ${result.retried}.`);
  });
  const upload = (url, done) => (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    attempt(async () => {
      if (url.endsWith("/confirm/") && !(await confirmAction({
        title: "Aplici confirmarea din 1C?", message: `Elementele din ${file.name} se marchează ca primite de 1C.`, confirm: "Aplică",
      }))) return;
      done(await request(url, { method: "POST", body: { company, xml: await file.text() } }));
    });
  };
  const onConfirm = upload("/api/sync1c/confirm/", (r) => setNotice(`Confirmate: ${r.confirmed}. Refuzate: ${r.errors}. Ignorate: ${r.ignored}.`));
  const onBalances = upload("/api/sync1c/reconcile/", (r) => setDifferences(r.differences));

  // Obiectul refuzat se deschide din rand: produsul, partenerul sau documentul lui.
  const openObject = (row) => ({
    product: () => refs.actions.productCard({ id: row.object, name: row.label }),
    partner: () => refs.actions.clientCard({ id: row.object, name: row.label }),
    document: () => refs.openSource(row.object),
  }[row.kind]?.());
  const refused = useReport({
    name: "sync1c-refused", title: "Refuzate de 1C", rows: data?.errors ?? [], find: text,
    open: openObject,
    extra: (row) => [{ label: "Trimite din nou doar acesta", onSelect: () => retry(row) }],
    empty: "Nimic refuzat.",
    columns: [
      { key: "label", title: "Obiect" }, { key: "kind", title: "Tip", value: (row) => KINDS[row.kind] ?? row.kind },
      { key: "message", title: "Motiv" }, { key: "time", title: "Când", cell: (row) => (row.time ? new Date(row.time).toLocaleString("ro-MD") : "—") },
    ],
  });
  return (
    <section className="content full" onKeyDown={refused.keys}>
      <div className="tools">
        <button className="primary" disabled={!data?.onec_configured || busy} onClick={() => startJob("push")}>Sincronizează cu 1C</button>
        <button disabled={!data?.onec_configured || busy} onClick={() => startJob("import")}>Preia nomenclatorul din 1C</button>
      </div>
      <p className="muted">Cu 1C se sincronizează produsele, agenții, intrările și ieșirile (facturile); banca, doar pe contul principal. Restul rămâne în DM.</p>
      {data && !data.onec_configured && <p className="notice">Legătura directă cu 1C nu este configurată pe server. Poți folosi fișierele de mai jos.</p>}
      {busy && <p className="notice" role="status">Sincronizarea este în lucru. Poți continua să lucrezi în aplicație.</p>}
      {jobState === "error" && <p className="error" role="alert">Sincronizarea a eșuat: {data.job.message}</p>}
      {jobState === "done" && <SyncResult job={data.job} />}
      {/* Cu legatura directa pornita, lucrul prin fisiere e doar o rezerva: sta strans, ca sa nu fie apasat din greseala. */}
      {(() => {
        const files = (
          <div className="tools">
            <button onClick={prepare}>Pregătește datele</button>
            <button onClick={invoices}>Creează fișierul cu facturi</button>
            <button disabled={!data?.counts.pending} onClick={build}>Creează pachetul</button>
            <label className="file-button">Încarcă răspunsul din 1C<input type="file" accept=".xml" onChange={onConfirm} /></label>
            <label className="file-button">Compară soldurile din 1C<input type="file" accept=".xml" onChange={onBalances} /></label>
          </div>
        );
        return data?.onec_configured ? <details className="flow-more file-way"><summary>Lucrul prin fișiere (rezervă, când legătura directă nu merge)</summary>{files}</details> : files;
      })()}
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {waiting.length > 0 && <p className="notice">Așteaptă semnarea în e-Factura: {waiting.join(", ")}.</p>}
      {skipped.map((row) => <p key={row.number} className="notice">{row.number} nu a intrat în fișier: {row.reason}.</p>)}
      <div className="sync-counts">
        {SYNC_STATES.map(([key, label]) => <p key={key}><strong>{data?.counts[key] ?? 0}</strong>{label}</p>)}
      </div>
      <div className="scroll fill">
        {differences && (
          <div className="card">
            <h2>Diferențe față de 1C</h2>
            {differences.length === 0 ? <p>Soldurile coincid.</p> : (
              <table>
                <thead><tr><th>Tip</th><th>Denumire</th><th className="num">Aplicație</th><th className="num">1C</th><th className="num">Diferență</th></tr></thead>
                <tbody>
                  {differences.map((row, index) => (
                    <tr key={index}>
                      <td>{SYNC_DIFFERENCE[row.kind]}</td><td>{row.name}</td>
                      <td className="num">{row.app}</td><td className="num">{row.other}</td><td className="num">{row.difference}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
        <InvoiceDefaults canEdit={refs.me?.role === "admin"} />
        {data?.errors.length > 0 && (
          <div className="card">
            <h2>Refuzate de 1C</h2>
            <div className="tools">
              <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută obiect sau motiv" value={text} onChange={(e) => setText(e.target.value)} />
              <button onClick={() => retry()}>Trimite din nou toate</button>
              {refused.tools}
            </div>
            {refused.view}
            {refused.menu}
          </div>
        )}
        <table>
          <thead><tr><th>Nr.</th><th>Tip</th><th>Creat la</th><th className="num">Obiecte</th><th></th></tr></thead>
          <tbody>
            {data?.packages.map((row) => (
              <tr key={row.id}>
                <td>{row.number}</td><td>{row.format === "efactura" ? "Facturi" : "Pachet"}</td>
                <td>{new Date(row.created_at).toLocaleString("ro-MD")}</td><td className="num">{row.items}</td>
                <td>
                  <button onClick={() => attempt(() => download(row.id, row.number, row.format))}>Descarcă</button>
                  {row.format === "efactura" && row.unconfirmed > 0 && <button onClick={() => loaded(row.id)}>Încărcat în 1C</button>}
                </td>
              </tr>
            ))}
            {data && !data.packages.length && <tr><td colSpan="5" className="muted">Nu există fișiere. Apasă „Creează fișierul cu facturi” sau „Pregătește datele”.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}
