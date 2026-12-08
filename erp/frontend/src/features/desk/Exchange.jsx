import { DateInput } from "../../components/DateInput.jsx";
import React, { useEffect, useState } from "react";
import { confirmAction } from "../../components/Confirm.jsx";
import { downloadFile, upload } from "../../lib/api.js";
import { quarter, today } from "../../lib/format.js";
import { canSee, isAdmin } from "../../layout/menus.js";
import { useRefs } from "../../state/refs.js";

const EXPORTS = [
  ["products", "Produse", "products", "Cod, denumire, cod de bare, unitate, grupă, TVA, preț, serii."],
  ["prices", "Prețuri pe grile", "products", "Cod, denumire, apoi câte o coloană pentru fiecare grilă de preț."],
  ["serials", "Serii", "products", "Cod, denumire, serie, depozit, stare (în stoc, vândută, la furnizor)."],
  ["partners", "Agenți", "partners", "Denumire, cod fiscal, cod TVA, adresă, telefon, e-mail, grupă."],
  ["documents", "Documente pe perioadă", null, "Tip, număr, dată, partener, depozit, total, TVA, stare."],
  ["stock", "Stoc pe depozite", "products", "Cod, denumire, depozit, cantitate."],
];
const STATUS = { new: ["good", "Nou"], changed: ["warn", "Se schimbă"], same: ["", "Neschimbat"], error: ["bad", "Greșit"] };
const IMPORTS = [
  ["products", "Produse", "Cod, Denumire, Cod de bare, Unitate, Grupă, TVA %, Preț de vânzare, Evidență pe serii"],
  ["partners", "Agenți", "Denumire, Cod fiscal, Cod TVA, Adresă, Oraș, Telefon, E-mail"],
  ["prices", "Prețuri pe grile", "Cod, apoi câte o coloană cu numele fiecărei grile; o celulă goală lasă prețul neschimbat"],
];
const FOUND_BY = {
  products: "Produsul existent se găsește după cod.",
  partners: "Agentul existent se găsește după codul fiscal, apoi după denumire.",
  prices: "Produsul se găsește după cod; un cod necunoscut este o greșeală.",
};

/** Cate randuri va scrie importul si daca se poate porni. */
export function importVerdict(summary) {
  if (!summary) return { ready: false, text: "" };
  const writes = summary.new + summary.changed;
  if (summary.error) return { ready: false, text: `${summary.error} ${summary.error === 1 ? "rând are" : "rânduri au"} greșeli. Corectează fișierul și încarcă-l din nou: nu se scrie nimic până atunci.` };
  if (!writes) return { ready: false, text: "Fișierul nu aduce nimic nou: toate rândurile sunt deja la fel în DM." };
  return { ready: true, text: `Se vor adăuga ${summary.new} și se vor schimba ${summary.changed}. ${summary.same} rămân la fel.` };
}

function Export() {
  const refs = useRefs();
  const [[from, to], setPeriod] = useState(quarter);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const run = async (kind) => {
    setBusy(kind);
    setError("");
    const period = kind === "documents" ? `&company=${refs.companies[0]?.id}&date_from=${from}&date_to=${to}` : "";
    try {
      await downloadFile(`/api/export/?kind=${kind}${period}`, `${kind}-${today()}.xlsx`);
    } catch (e) {
      setError(e.message);
    }
    setBusy("");
  };
  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="scroll">
        <table>
          <thead><tr><th>Ce</th><th>Coloane</th><th>Perioada</th><th></th></tr></thead>
          <tbody>
            {EXPORTS.filter(([, , area]) => !area || canSee(refs.me, area)).map(([kind, title, , columns]) => (
              <tr key={kind}>
                <td>{title}</td>
                <td className="wrap muted">{columns}</td>
                <td>
                  {kind === "documents" && (
                    <span className="row-form">
                      <DateInput aria-label="De la" value={from} onChange={(e) => setPeriod([e.target.value, to])} />
                      <DateInput aria-label="Până la" value={to} onChange={(e) => setPeriod([from, e.target.value])} />
                    </span>
                  )}
                </td>
                <td className="num"><button type="button" className="primary" disabled={Boolean(busy)} onClick={() => run(kind)}>{busy === kind ? "Se pregătește…" : "Descarcă"}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Import() {
  const refs = useRefs();
  const [kind, setKind] = useState("products");
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (apply) => {
    const form = new FormData();
    form.append("kind", kind);
    form.append("file", file);
    if (apply) form.append("apply", "1");
    return upload("/api/import/", form);
  };
  const check = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setPreview(await send(false));
    } catch (e) {
      setPreview(null);
      setError(e.message);
    }
    setBusy(false);
  };
  const verdict = importVerdict(preview?.summary);
  const apply = async () => {
    const title = IMPORTS.find(([code]) => code === kind)[1].toLowerCase();
    if (!(await confirmAction({
      title: `Imporți ${title}?`, confirm: "Importă",
      message: `${verdict.text} ${kind === "products" ? "Produsele noi și cele schimbate intră și în lista de trimis în 1C." : ""}`,
    }))) return;
    setBusy(true);
    setError("");
    try {
      const { applied } = await send(true);
      setNotice(`Import încheiat: ${applied.new} adăugate, ${applied.changed} schimbate.`);
      setPreview(null);
      setFile(null);
      refs.bump();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  const columns = IMPORTS.find(([code]) => code === kind)[2];
  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      <form className="card grid" onSubmit={check}>
        <label>Ce imporți
          <select value={kind} onChange={(e) => { setKind(e.target.value); setPreview(null); }}>
            {IMPORTS.map(([code, title]) => <option key={code} value={code}>{title}</option>)}
          </select>
        </label>
        <label>Fișierul Excel (.xlsx sau .xls)
          <input type="file" accept=".xlsx,.xls" onChange={(e) => { setFile(e.target.files[0] ?? null); setPreview(null); }} />
        </label>
        <button className="primary" disabled={busy || !file}>{busy && !preview ? "Se citește…" : "Arată ce s-ar schimba"}</button>
      </form>
      <p className="muted small">Coloane: {columns}. {FOUND_BY[kind]}</p>
      {preview && (
        <>
          <p className={verdict.ready ? "notice" : "error"} role="status">{verdict.text}</p>
          {verdict.ready && <button type="button" className="primary fit" disabled={busy} onClick={apply}>{busy ? "Se importă…" : "Importă"}</button>}
          <div className="scroll fill">
            <table>
              <thead><tr><th className="num">Rândul</th><th>Denumire</th><th>Ce se întâmplă</th><th>Detalii</th></tr></thead>
              <tbody>
                {preview.rows.filter((row) => row.status !== "same").map((row) => (
                  <tr key={row.line}>
                    <td className="num">{row.line}</td>
                    <td>{row.name || "—"}</td>
                    <td><span className={`pill-state ${STATUS[row.status][0]}`}>{STATUS[row.status][1]}</span></td>
                    <td className="wrap">
                      {row.message}
                      {Object.entries(row.changes).map(([field, [before, after]]) => <div key={field}><b>{field}</b>: <s>{before}</s> → {after}</div>)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {preview.total > preview.rows.length && <p className="muted small">Sunt arătate primele {preview.rows.length} din {preview.total} rânduri.</p>}
        </>
      )}
    </>
  );
}

/* Import si export de date. Importul il face doar administratorul. */
export function Exchange({ tab: asked, asked: when }) {
  const refs = useRefs();
  const admin = isAdmin(refs.me);
  const [tab, setTab] = useState(asked === "import" && admin ? "import" : "export");
  useEffect(() => { if (asked) setTab(asked === "import" && admin ? "import" : "export"); }, [asked, when, admin]);
  return (
    <section className="content">
      <h2>Import și export</h2>
      <nav className="doc-tabs" aria-label="Import și export">
        <button type="button" className={tab === "export" ? "active" : ""} onClick={() => setTab("export")}>Export</button>
        {admin && <button type="button" className={tab === "import" ? "active" : ""} onClick={() => setTab("import")}>Import</button>}
      </nav>
      {tab === "export" ? <Export /> : <Import />}
    </section>
  );
}
