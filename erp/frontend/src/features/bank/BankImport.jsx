import { DateInput } from "../../components/DateInput.jsx";
import { useRemembered } from "../../lib/listPrefs.js";
import React, { useMemo, useState } from "react";
import { Picker } from "../../components/Picker.jsx";
import { useList } from "../../hooks/useList.js";
import { request, upload as send } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { shownDate } from "../../lib/dateText.js";

const STATES = { new: ["De ales", "warn"], ready: ["Gata", "info"], posted: ["Înregistrat", "ok"], ignored: ["Ignorat", ""] };

/* Extrasele bancare: incarci fisierul, verifici potrivirile, inregistrezi incasarile si platile. */
export function BankImport() {
  const refs = useRefs();
  const partnerOptions = useMemo(() => refs.partners.map((p) => ({ value: p.id, label: p.name, hint: p.fiscal_code })), [refs.partners]);
  const banks = refs.moneyAccounts.filter((a) => a.kind === "bank");
  const [account, setAccount] = useState("");
  const [current, setCurrent] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [onlyNew, setOnlyNew] = useRemembered("bank-import", "open", false);
  const history = useList("/api/bank/imports/", current?.id ?? 0).rows;
  const expenses = refs.categories.filter((c) => c.kind === "expense");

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
  const upload = (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    attempt(async () => {
      const body = new FormData();
      body.append("account", account || banks[0]?.id);
      body.append("file", file);
      const result = await send("/api/bank/imports/", body);
      setCurrent(result);
      setNotice(result.lines.length ? `${result.lines.length} rânduri noi din ${file.name}.` : "Extrasul nu are rânduri noi: au fost încărcate deja.");
    });
  };
  const today = new Date().toISOString().slice(0, 10);
  const [[from, to], setPeriod] = useState([today.slice(0, 8) + "01", today]);
  const chosen = banks.find((a) => String(a.id) === String(account || banks[0]?.id));
  const fromMaib = () => attempt(async () => {
    const result = await request("/api/bank/maib/statement/", { method: "POST", body: { account: chosen.id, date_from: from, date_to: to } });
    setCurrent(result);
    const close = result.bank_closing === null ? "" : ` Sold final în bancă: ${money(result.bank_closing)}.`;
    setNotice(`${result.lines.length ? `${result.lines.length} rânduri noi din maib.` : "Nicio tranzacție nouă în maib pentru perioada aleasă."}${close}`);
  });
  const open = (id) => attempt(async () => setCurrent(await request(`/api/bank/imports/${id}/`)));
  const change = (line, patch) => attempt(async () => {
    const updated = await request(`/api/bank/lines/${line.id}/`, { method: "PATCH", body: patch });
    setCurrent((c) => ({ ...c, lines: c.lines.map((row) => (row.id === line.id ? updated : row)) }));
  });
  const postAll = () => attempt(async () => {
    if (!(await confirmAction({
      title: `Înregistrezi ${ready} rânduri?`, message: "Se creează încasările și plățile din extras. Se pot anula apoi din jurnal, document cu document.", confirm: "Înregistrează",
    }))) return;
    const result = await request(`/api/bank/imports/${current.id}/post/`, { method: "POST" });
    setCurrent(await request(`/api/bank/imports/${current.id}/`));
    setNotice(`Înregistrate: ${result.posted} încasări și plăți.`);
    refs.bump();
  });

  const ready = current?.lines.filter((l) => l.state === "ready").length ?? 0;
  const waiting = current?.lines.filter((l) => l.state === "new").length ?? 0;

  const needle = text.trim().toLowerCase();
  const shown = (current?.lines ?? []).filter((line) => (!onlyNew || line.state === "new")
    && (!needle || `${line.counterparty} ${line.fiscal_code} ${line.purpose}`.toLowerCase().includes(needle)));
  return (
    <section className="content full">
      <div className="tools">
        <label className="row">Cont
          <select value={account || banks[0]?.id || ""} onChange={(e) => setAccount(e.target.value)}>
            {banks.map((a) => <option key={a.id} value={a.id}>{a.name}{a.iban ? ` · ${a.iban}` : ""}</option>)}
          </select>
        </label>
        <label className="file-button">
          Încarcă extrasul
          <input type="file" accept=".txt,.csv,.dbf" onChange={upload} disabled={busy || !banks.length} />
        </label>
        {chosen?.bank_ref && (
          <>
            <label className="row">De la<DateInput value={from} onChange={(e) => setPeriod([e.target.value, to])} /></label>
            <label className="row">până la<DateInput value={to} onChange={(e) => setPeriod([from, e.target.value])} /></label>
            <button disabled={busy || !from || !to} onClick={fromMaib}>Din maib</button>
          </>
        )}
        <select aria-label="Extrase încărcate" value={current?.id ?? ""} onChange={(e) => e.target.value && open(e.target.value)}>
          <option value="">Extrase încărcate…</option>
          {history.map((h) => <option key={h.id} value={h.id}>{new Date(h.created_at).toLocaleDateString("ro-MD")} · {h.filename} · {h.waiting} de rezolvat</option>)}
        </select>
        {current && <button className="primary" disabled={busy || !ready} onClick={postAll}>Înregistrează {ready} rânduri gata</button>}
        {current && <button type="button" className="toggle" aria-pressed={onlyNew} onClick={() => setOnlyNew(!onlyNew)}>Doar de ales ({current.lines.filter((line) => line.state === "new").length})</button>}
        {current && <input type="search" aria-label="Caută" placeholder="Caută contrapartidă sau destinație" value={text} onChange={(e) => setText(e.target.value)} />}
      </div>
      {!banks.length && <p className="notice">Adaugă întâi contul bancar, cu IBAN, în Nomenclatoare → Conturi și articole.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {current ? (
        <div className="scroll fill">
          <table>
            <thead><tr><th>Data</th><th className="num">Sumă</th><th>Contrapartida</th><th>Destinația</th><th>Partener</th><th>Articol (OPEX)</th><th>Stare</th><th></th></tr></thead>
            <tbody>
              {shown.map((line) => {
                const [label, tone] = STATES[line.state];
                const done = line.state === "posted";
                return (
                  <tr key={line.id}>
                    <td>{shownDate(line.date)}</td>
                    <td className={`num ${Number(line.amount) < 0 ? "negative" : "positive"}`}>{money(line.amount)}</td>
                    <td>{line.counterparty}<div className="muted small">{line.fiscal_code}</div></td>
                    <td className="purpose">{line.purpose}</td>
                    <td>
                      <Picker
                        label="Partener" value={line.partner ?? ""} disabled={done} placeholder="—" emptyLabel="Fără partener"
                        options={partnerOptions} onChange={(id) => change(line, { partner: id || null })}
                      />
                    </td>
                    <td>
                      {Number(line.amount) < 0 ? (
                        <select aria-label="Articol" value={line.category ?? ""} disabled={done} onChange={(e) => change(line, { category: e.target.value || null })}>
                          <option value="">—</option>
                          {expenses.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                        </select>
                      ) : <span className="muted">încasare</span>}
                    </td>
                    <td><span className={`state ${tone}`}>{done ? `${label} ${line.document_number}` : label}</span></td>
                    <td>{!done && line.state !== "ignored" && <button type="button" className="link" onClick={() => change(line, { ignore: true })}>Ignoră</button>}</td>
                  </tr>
                );
              })}
              {!shown.length && <tr><td colSpan="8" className="muted">{current.lines.length ? "Nimic în acest filtru." : "Niciun rând nou."}</td></tr>}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted empty">Încarcă exportul DBF din maib (cel folosit de încărcarea din 1C), formatul „Client-Bank” (1CClientBankExchange, .txt) sau CSV cu coloanele Data, Debit, Credit, Contrapartida, IDNO, Destinația. Același extras încărcat de două ori nu dublează nimic.</p>
      )}
      {current && <p className="muted list-foot">{ready} gata · {waiting} de ales · plățile fără partener primesc articolul după cuvintele din destinație</p>}
    </section>
  );
}
