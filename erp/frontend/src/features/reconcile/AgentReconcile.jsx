import React, { useMemo, useState } from "react";
import { Picker } from "../../components/Picker.jsx";
import { useList } from "../../hooks/useList.js";
import { request, upload as send } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { shownDate as day } from "../../lib/dateText.js";

const num = (value) => (value == null || value === "" ? "—" : money(value));
const rate = (value) => (value == null ? "—" : Number(value).toFixed(4));
const TABS = [
  ["check", "De verificat"], ["agent_only", "Doar la agent"], ["dm_only", "Doar în DM"],
  ["matched", "Potrivite"], ["ignored", "Ignorate"], ["statement", "Fișa în valută"],
];
const KIND = { invoice: "Factură", payment: "Plată", return: "Retur", other: "Altele" };

/** Liniile din fiecare fila: potrivitele includ si cele acceptate de mana. */
export function linesFor(lines, tab) {
  if (tab === "matched") return lines.filter((l) => l.state === "matched" || l.state === "accepted");
  return lines.filter((l) => l.state === tab);
}

/** Verificarea lunara cu agentul in valuta: incarci raportul lui, DM il pune langa documentele din DM,
    ia cursul agentului pentru raport si arata ce nu se potriveste. Contabilitatea in lei nu se schimba. */
export function AgentReconcile() {
  const refs = useRefs();
  const partners = useMemo(() => refs.partners.filter((p) => !p.disabled).map((p) => ({ value: p.id, label: p.name, hint: p.fiscal_code })), [refs.partners]);
  const [partner, setPartner] = useState("");
  const [current, setCurrent] = useState(null);
  const [tab, setTab] = useState("check");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const history = useList(`/api/reconciliations/${partner ? `?partner=${partner}` : ""}`, current?.id ?? 0).rows;

  const attempt = async (work) => {
    try {
      setError("");
      setNotice("");
      setBusy(true);
      await work();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const uploadFile = (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    attempt(async () => {
      const body = new FormData();
      body.append("partner", partner);
      body.append("file", file);
      const result = await send("/api/reconciliations/", body);
      setCurrent(result);
      const todo = result.lines.filter((l) => l.state === "check" || l.state === "agent_only").length;
      setTab(todo ? (result.lines.some((l) => l.state === "check") ? "check" : "agent_only") : "matched");
      setNotice(`${result.lines.length} linii citite din ${file.name}, perioada ${day(result.date_from)}–${day(result.date_to)}.`);
    });
  };
  const open = (id) => attempt(async () => {
    const found = await request(`/api/reconciliations/${id}/`);
    setCurrent(found);
    setPartner(found.partner);
    setTab(found.lines.some((l) => l.state === "check") ? "check" : found.lines.some((l) => l.state === "agent_only") ? "agent_only" : "matched");
  });
  const setLine = (line, patch) => attempt(async () => {
    setCurrent(await request(`/api/reconciliations/${current.id}/line/`, { method: "POST", body: { line: line.id, ...patch } }));
  });
  const WARN = {
    close: { title: "Închizi luna?", message: "Cursurile agentului se fixează pe documente și intră în fișa în valută. Aceeași perioadă nu se mai poate încărca.", confirm: "Închide luna" },
    reopen: { title: "Redeschizi verificarea?", message: "Cursurile fixate la închidere se scot, iar fișa în valută revine la cursul BNM pentru aceste documente.", confirm: "Redeschide", danger: true },
  };
  const act = (verb, message) => attempt(async () => {
    if (WARN[verb] && !(await confirmAction(WARN[verb]))) return;
    setCurrent(await request(`/api/reconciliations/${current.id}/${verb}/`, { method: "POST" }));
    if (message) setNotice(message);
  });
  const remove = () => attempt(async () => {
    if (!(await confirmAction({ title: "Ștergi verificarea?", message: "Liniile și legăturile făcute de mână se pierd. Raportul se poate încărca din nou.", confirm: "Șterge", danger: true }))) return;
    await request(`/api/reconciliations/${current.id}/`, { method: "DELETE" });
    setCurrent(null);
  });

  const closed = current?.state === "closed";
  const lines = current?.lines ?? [];
  const count = (key) => (key === "dm_only" ? current?.dm_only.length ?? 0 : key === "statement" ? null : linesFor(lines, key).length);

  return (
    <section className="content full reconcile">
      <div className="tools">
        <div className="row picker-row">
          <Picker options={partners} value={partner} onChange={(value) => { setPartner(value ?? ""); if (String(value ?? "") !== String(current?.partner ?? "")) setCurrent(null); }} placeholder="Agentul (partenerul)" label="Agentul" />
        </div>
        <label className={`file-button${!partner || busy ? " disabled" : ""}`}>
          Încarcă raportul agentului
          <input type="file" accept=".xls,.xlsx" onChange={uploadFile} disabled={!partner || busy} />
        </label>
        <select aria-label="Verificări" value={current?.id ?? ""} onChange={(e) => e.target.value && open(e.target.value)}>
          <option value="">Verificări încărcate…</option>
          {history.map((h) => (
            <option key={h.id} value={h.id}>
              {h.partner_name} · {day(h.date_from)}–{day(h.date_to)} · {h.state === "closed" ? "închisă" : `${h.to_check} de verificat`}
            </option>
          ))}
        </select>
        {current && !closed && <button type="button" disabled={busy} onClick={() => act("rematch", "Am potrivit din nou liniile neatinse.")}>Potrivește din nou</button>}
        {current && !closed && <button type="button" className="primary" disabled={busy} onClick={() => act("close", "Luna e închisă: cursurile agentului intră în fișa în valută.")}>Închide luna</button>}
        {current && closed && <button type="button" disabled={busy} onClick={() => act("reopen", "Verificarea e redeschisă.")}>Redeschide</button>}
        {current && !closed && <button type="button" className="ghost" disabled={busy} onClick={remove}>Șterge</button>}
        {notice && <span className="notice-inline" role="status">{notice}</span>}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {!current && (
        <p className="muted empty">
          Alege agentul și încarcă raportul lui de la sfârșitul lunii (actul de verificare din 1C sau raportul pe client cu lei și valută).
          DM pune fiecare linie lângă factura sau plata din DM, ia cursul agentului pentru rapoarte și arată ce nu se potrivește.
        </p>
      )}
      {current && <Summary data={current} />}
      {current && (
        <>
          <nav className="doc-tabs" aria-label="Rezultatul verificării">
            {TABS.map(([key, title]) => (
              <button key={key} type="button" className={tab === key ? "active" : ""} onClick={() => setTab(key)}>
                {title}{count(key) != null ? ` (${count(key)})` : ""}
              </button>
            ))}
          </nav>
          {tab === "statement" ? <CurrencyStatement key={`${current.id}-${current.state}`} sections={current.sections} /> : tab === "dm_only" ? (
            <DmOnly rows={current.dm_only} currency={current.sections[0]?.currency} />
          ) : (
            <LineTable lines={linesFor(lines, tab)} dmOnly={current.dm_only} closed={closed} busy={busy} onChange={setLine} tab={tab} />
          )}
        </>
      )}
    </section>
  );
}

function Summary({ data }) {
  const currency = data.sections[0]?.currency ?? "USD";
  const diff = Number(data.dm_closing) - Number(data.agent_closing);
  const fx = data.fx_difference != null ? Number(data.fx_difference) : null;
  return (
    <div className="alert-cards">
      {data.sections.map((s) => (
        <div key={s.id} className={`alert-card${s.consistent ? "" : " old"}`}>
          <span>{s.name} → {s.contract_name || "fără contract"}</span>
          <strong>{num(s.closing)} <small>{s.currency}</small></strong>
          <span className="muted">început {num(s.opening)}{s.consistent ? "" : " · raportul nu se închide: verifică totalurile"}</span>
        </div>
      ))}
      <div className={`alert-card${Math.abs(diff) > 0.05 ? " old" : ""}`}>
        <span>Sold după DM</span>
        <strong>{num(data.dm_closing)} <small>{currency}</small></strong>
        <span className="muted">{Math.abs(diff) > 0.05 ? `diferență față de agent: ${money(diff)} ${currency}` : "egal cu agentul"}</span>
      </div>
      {fx != null && (
        <div className="alert-card" title="Cât valorează datoria în valută la sfârșit, minus cât valora la început, minus ce s-a facturat și plătit în lei în perioadă.">
          <span>Diferența de curs în perioadă</span>
          <strong>{money(fx)} <small>lei</small></strong>
          <span className="muted">
            {fx > 0 ? "datoria în valută ne-a costat mai mult" : fx < 0 ? "am câștigat din curs" : "fără diferență"} ·
            {" "}{money(data.agent_closing)} {currency} × {rate(data.closing_rate)} = {money(data.agent_closing_lei)} lei
          </span>
        </div>
      )}
      <div className="alert-card">
        <span>{data.state === "closed" ? "Închisă" : "În lucru"}</span>
        <strong>{day(data.date_from)}–{day(data.date_to)}</strong>
        <span className="muted">{data.file_name}{data.closed_by ? ` · ${data.closed_by}` : ""}</span>
      </div>
    </div>
  );
}

function LineTable({ lines, dmOnly, closed, busy, onChange, tab }) {
  if (!lines.length) return <p className="muted empty">{tab === "check" ? "Nimic de verificat." : "Nicio linie aici."}</p>;
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Data</th><th>La agent</th><th className="num">Lei</th><th className="num">Valută</th><th className="num">Curs</th>
            <th className="num">BNM</th><th>În DM</th><th>De știut</th>{!closed && <th />}
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <tr key={line.id}>
              <td>{day(line.date)}</td>
              <td title={line.note}>{KIND[line.kind]} {line.number}{line.note ? <span className="muted"> · {line.note.slice(0, 40)}</span> : null}</td>
              <td className="num">{num(line.lei ?? line.dm_lei)}</td>
              <td className={`num ${Number(line.amount) < 0 ? "in" : ""}`}>{num(line.amount)}</td>
              <td className="num">{rate(line.rate)}</td>
              <td className="num muted">{rate(line.bnm_rate)}</td>
              <td>
                {closed ? (line.document_label || "—") : (
                  <select aria-label="Documentul din DM" value={line.document ?? ""} disabled={busy} onChange={(e) => onChange(line, { document: e.target.value ? Number(e.target.value) : "" })}>
                    <option value="">— niciun document —</option>
                    {line.document && <option value={line.document}>{line.document_label}</option>}
                    {dmOnly.map((row) => <option key={row.document} value={row.document}>{row.title} {row.number} din {day(row.date)} · {money(row.lei)} lei</option>)}
                  </select>
                )}
              </td>
              <td>{line.issues.length ? <ul className="issues">{line.issues.map((issue) => <li key={issue}>{issue}</li>)}</ul> : <span className="muted">—</span>}</td>
              {!closed && (
                <td className="actions">
                  {line.state !== "accepted" && line.state !== "ignored" && line.document && <button type="button" className="link" disabled={busy} onClick={() => onChange(line, { state: "accepted" })}>Acceptă</button>}
                  {line.state !== "ignored" && <button type="button" className="link" disabled={busy} onClick={() => onChange(line, { state: "ignored" })}>Ignoră</button>}
                  {(line.state === "ignored" || line.state === "accepted") && <button type="button" className="link" disabled={busy} onClick={() => onChange(line, { state: "auto" })}>Anulează</button>}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DmOnly({ rows, currency }) {
  if (!rows.length) return <p className="muted empty">Toate documentele din DM din perioada asta sunt și la agent.</p>;
  return (
    <div className="scroll">
      <p className="muted list-note">Documente din DM pe care agentul nu le are. Le legi de o linie din fila „Doar la agent”, sau îi ceri agentului să le înregistreze.</p>
      <table>
        <thead><tr><th>Data</th><th>Document</th><th className="num">Lei</th><th className="num">≈ {currency} la BNM</th><th className="num">BNM</th></tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.document}>
              <td>{day(row.date)}</td><td>{row.title} {row.number}</td><td className="num">{money(row.lei)}</td>
              <td className="num">{num(row.amount)}</td><td className="num muted">{rate(row.rate)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CurrencyStatement({ sections }) {
  const contracts = sections.filter((s) => s.contract);
  const [contract, setContract] = useState(contracts[0]?.contract ?? "");
  const { rows: data, error } = useList(contract ? `/api/contracts/${contract}/statement/` : null);
  return (
    <div className="scroll">
      <div className="tools">
        <label className="row">Contract
          <select value={contract} onChange={(e) => setContract(e.target.value)}>
            {contracts.map((s) => <option key={s.contract} value={s.contract}>{s.contract_name} ({s.currency})</option>)}
          </select>
        </label>
        <span className="muted">Cursul agentului pentru documentele din lunile închise; pentru restul, cursul BNM (provizoriu).</span>
      </div>
      {error && <p className="error">{error}</p>}
      {data?.rows && (
        <table>
          <thead><tr><th>Data</th><th>Document</th><th className="num">Lei</th><th className="num">Curs</th><th className="num">{data.currency}</th><th className="num">Sold {data.currency}</th></tr></thead>
          <tbody>
            <tr className="muted"><td colSpan="5">Sold inițial</td><td className="num">{money(data.opening)}</td></tr>
            {data.rows.map((row) => (
              <tr key={row.document}>
                <td>{day(row.date)}</td><td>{row.title} {row.number}</td><td className="num">{money(row.lei)}</td>
                <td className="num">{rate(row.rate)}{row.source === "bnm" && <span className="tag tiny">BNM</span>}{row.source === "dealer" && <span className="tag tiny" title="Cursul agentului din acea zi, din raportul lui">cursul zilei</span>}{row.source === "estimate" && <span className="tag tiny" title="Raportul agentului încă n-a venit: cursul maib (vinde)">estimat</span>}</td>
                <td className="num">{money(row.amount)}</td><td className="num">{money(row.balance)}</td>
              </tr>
            ))}
            <tr><td colSpan="5"><strong>Sold final</strong></td><td className="num"><strong>{money(data.closing)}</strong></td></tr>
          </tbody>
        </table>
      )}
    </div>
  );
}
