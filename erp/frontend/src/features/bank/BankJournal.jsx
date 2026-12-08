import { DateInput } from "../../components/DateInput.jsx";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { Picker } from "../../components/Picker.jsx";
import { confirmAction } from "../../components/Confirm.jsx";
import { request, requestHtml } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { BankRules } from "./BankRules.jsx";
import { Cutover } from "./Cutover.jsx";
import { shownDate as day } from "../../lib/dateText.js";

const HUB = [["journal", "Jurnal"], ["rules", "Reguli contabile"], ["cutover", "Trecerea pe DM"]];
const STATE = { new: ["De ales", "!"], ready: ["Gata", "•"], posted: ["Înregistrat", "✓"], ignored: ["Ignorat", "–"] };
const ACCOUNTS_1C = [
  ["221.1", "clienți"], ["521.1", "furnizori"], ["713.9", "servicii bancare"], ["534.2", "TVA"],
  ["534.7", "impozit pe venit"], ["533.1", "asigurări sociale"], ["533.3", "asistență medicală"], ["533.4", "contribuții individuale"],
];
const today = () => new Date().toISOString().slice(0, 10);
const monthStart = () => `${today().slice(0, 8)}01`;
const daysAgo = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10);
const sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

function onecLabel(line) {
  if (line.onec_state === "in1c") return ["În 1C", "ok"];
  if (line.onec_state === "diff") return ["Altfel în 1C", "warn"];
  return ["—", ""];
}

/* Fișa unei tranzacții, ca documentul din 1C: sus ce a dat banca, jos ce se alege pentru DM și 1C. */
function TransactionCard({ line, locked, onChange, onClose, onNewPartner, partnerOptions, expenses, openDocument }) {
  const [corr, setCorr] = useState(line.corr_account);
  const [cashflow, setCashflow] = useState(line.cashflow_code);
  const [invoices, setInvoices] = useState([]);
  const [history, setHistory] = useState([]);
  useEffect(() => setCorr(line.corr_account), [line.corr_account]);
  useEffect(() => setCashflow(line.cashflow_code), [line.cashflow_code]);
  useEffect(() => {
    request(`/api/bank/lines/${line.id}/invoices/`).then(setInvoices).catch(() => setInvoices([]));
    request(`/api/bank/lines/${line.id}/`).then((data) => setHistory(data.history)).catch(() => setHistory([]));
  }, [line.id, line.partner, line.state]);
  const done = line.state === "posted" || locked;
  const [state] = STATE[line.state];
  const [onec] = onecLabel(line);
  return (
    <Dialog
      title={`${Number(line.amount) > 0 ? "Încasare" : "Plată"} ${line.number ? `nr. ${line.number}` : ""} din ${day(line.date)}`}
      subtitle={`${state} · 1C: ${onec === "—" ? "netrimis" : onec}`}
      size="bank-card"
      onClose={onClose}
      footer={(
        <>
          {line.document && <button type="button" onClick={() => openDocument(Number(line.amount) > 0 ? "cash_in" : "cash_out", line.document)}>Deschide {line.document_number}</button>}
          {!done && line.state !== "ignored" && <button type="button" onClick={() => onChange(line, { ignore: true })}>Ignoră</button>}
          {!done && !line.partner && !line.transfer && (line.fiscal_code || line.counterparty) && (
            <button type="button" onClick={() => onNewPartner(line)}>Partener nou din extras</button>
          )}
          <span className="spacer" />
          <button type="button" className="primary" data-autofocus onClick={onClose}>Închide</button>
        </>
      )}
    >
      <dl className="bank-card-facts">
        <div><dt>Suma</dt><dd className={Number(line.amount) < 0 ? "negative" : "positive"}>{money(line.amount)}</dd></div>
        <div><dt>Contrapartida</dt><dd>{line.counterparty || "—"}</dd></div>
        <div><dt>Cod fiscal</dt><dd>{line.fiscal_code || "—"}</dd></div>
        <div><dt>IBAN</dt><dd>{line.iban || "—"}</dd></div>
        <div className="wide"><dt>Destinația plății</dt><dd>{line.purpose || "—"}</dd></div>
        {line.transaction_id && <div className="wide"><dt>Tranzacția maib</dt><dd className="muted">{line.transaction_id}</dd></div>}
      </dl>
      <div className="grid bank-card-edit">
        <label className="wide">Partener
          <Picker label="Partener" value={line.partner ?? ""} disabled={done} placeholder="—" emptyLabel="Fără partener"
            options={partnerOptions} onChange={(id) => onChange(line, { partner: id || null })} />
        </label>
        <label>Contract
          <select value={line.contract ?? ""} disabled={done || !line.partner} onChange={(e) => onChange(line, { contract: e.target.value || null })}>
            <option value="">—</option>
            {line.contracts.map((c) => <option key={c.id} value={c.id}>{c.name}{c.kind === "cash" ? " · numerar" : ""}</option>)}
          </select>
        </label>
        <label>Cont 1C
          <input list="bank-accounts-1c" value={corr} disabled={line.onec_state === "in1c"} onChange={(e) => setCorr(e.target.value)}
            onBlur={() => corr !== line.corr_account && onChange(line, { corr_account: corr })} />
        </label>
        {Number(line.amount) < 0 && (
          <label>Articol
            <select value={line.category ?? ""} disabled={done} onChange={(e) => onChange(line, { category: e.target.value || null })}>
              <option value="">—</option>
              {expenses.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
        )}
        {line.sub_kind && <label>Subconto 1C<input value={`${line.sub_kind} ${line.sub_code}`} disabled /></label>}
        <label>Flux de numerar
          <input value={cashflow} disabled={done} placeholder="1/2" onChange={(e) => setCashflow(e.target.value)}
            onBlur={() => cashflow !== line.cashflow_code && onChange(line, { cashflow_code: cashflow })} />
        </label>
        {line.partner && (
          <label className="wide">{Number(line.amount) > 0 ? "Factura achitată" : "Intrarea achitată"}
            <select value={line.invoice ?? ""} disabled={done} onChange={(e) => onChange(line, { invoice: e.target.value || null })}>
              <option value="">— fără factură —</option>
              {line.invoice && !invoices.some((i) => i.id === line.invoice) && <option value={line.invoice}>{line.invoice_number}</option>}
              {invoices.map((i) => <option key={i.id} value={i.id}>{i.number} din {day(i.date)} · {money(i.total)} · rest {money(i.remaining)}</option>)}
            </select>
          </label>
        )}
        <label className="check wide"><input type="checkbox" checked={line.transfer} disabled={done} onChange={(e) => onChange(line, { transfer: e.target.checked })} />Transfer între conturile proprii{line.pair ? " · pereche găsită" : ""}</label>
      </div>
      {line.rule_name && <p className="muted small">Completat după regula „{line.rule_name}”.</p>}
      {history.length > 0 && (
        <details className="bank-history">
          <summary>Istoric ({history.length})</summary>
          {history.map((h, index) => (
            <div key={index} className="sync-row"><span className="muted">{new Date(h.at).toLocaleString("ro-MD")} · {h.user || "automat"}</span> {h.field}: {h.old || "—"} → {h.new || "—"}</div>
          ))}
        </details>
      )}
    </Dialog>
  );
}

function SyncReport({ report, onClose }) {
  const checks = report.checks ?? [];
  const bad = checks.filter((c) => !c.ok);
  return (
    <Dialog title="Sincronizare cu 1C" onClose={onClose} footer={<button className="primary" onClick={onClose}>Închide</button>}>
      <p className={bad.length || report.errors?.length ? "error" : "notice"}>
        {report.sent?.length ? `Trimise în 1C: ${report.sent.length} extrase.` : "Nimic nou de trimis."}
        {checks.length > 0 && (bad.length ? ` ${bad.length} zile nu se potrivesc.` : " Soldurile din 1C se potrivesc cu maib și DM.")}
      </p>
      {[...(report.sent ?? []).map((s) => [`${day(s.date)} · ${s.account}`, `extrasul ${s.document}, ${s.rows} rânduri`, "ok"]),
        ...(report.skipped ?? []).flatMap((s) => s.problems.map((p) => [`${day(s.date)} · ${s.account}`, p, "warn"])),
        ...(report.errors ?? []).map((s) => [`${day(s.date)} · ${s.account}`, s.message, "warn"]),
        ...bad.flatMap((c) => c.problems.map((p) => [`${day(c.date)} · ${c.account}`, p, "warn"]))].map(([where, what, tone], index) => (
        <div key={index} className="sync-row"><span className={`state ${tone}`}>{where}</span> {what}</div>
      ))}
    </Dialog>
  );
}

const days1 = (n) => `${n} ${n === 1 ? "zi" : "zile"}`;
const accountLabel = (card) => (card ? `${card.card ? "Card" : "Cont"} ${card.currency} ··${card.iban.slice(-4)}` : "");

function AccountCards({ cards, current, onPick }) {
  return (
    <div className="bank-cards" role="tablist" aria-label="Conturi">
      {cards.map((card) => (
        <button key={card.id} type="button" role="tab" aria-selected={current === card.id}
          className={`bank-card ${current === card.id ? "picked" : ""}`} onClick={() => onPick(current === card.id ? null : card.id)}>
          <span className={`dot ${card.status}`} aria-hidden="true" />
          <span className="bank-card-name">{accountLabel(card)}{card.main && <span className="tag tiny">principal</span>}</span>
          <strong className={`bank-card-balance ${card.bank && Number(card.bank.balance) < 0 ? "negative" : ""}`}>
            {card.bank ? money(card.bank.balance) : "—"} <small>{card.currency}</small>
          </strong>
          <span className={`small ${balancesAgree(card) ? "muted" : "differs"}`} title="După trecerea pe DM, banca, DM și 1C trebuie să arate aceeași sumă">
            DM {money(card.dm)} · {card.in_1c === false ? "doar în DM" : `1C ${card.onec ? money(card.onec.balance) : card.linked_1c ? "—" : "nelegat"}`}
          </span>
          <span className="small bank-card-todo">
            {card.pending > 0 && <span className="state warn">{card.pending} de înregistrat</span>}
            {card.to1c > 0 && <span className="state info">{card.to1c} pentru 1C</span>}
            {card.only_1c > 0 && <span className="state">{card.only_1c} doar în 1C</span>}
          </span>
        </button>
      ))}
    </div>
  );
}

/* „Înregistrează plățile”: zilele pe conturi, cu bife; în DM și în 1C (bifat implicit). */
function RegisterDialog({ company, accounts, cards, preset, onClose, onDone }) {
  const [plan, setPlan] = useState(null);
  const [chosen, setChosen] = useState(new Set());
  const [toDm, setToDm] = useState(true);
  const [toOnec, setToOnec] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const query = new URLSearchParams({ company: company ?? "", accounts: accounts.join(",") });
    request(`/api/bank/journal/plan/?${query}`).then((rows) => {
      setPlan(rows);
      setChosen(new Set(preset?.length ? preset : rows.filter((r) => r.to_dm || (r.to_1c && !r.problems_1c.length)).map((r) => r.key)));
    }).catch((e) => setError(e.message));
  }, [company, accounts, preset]);
  const flip = (keys, on) => setChosen((set) => { const next = new Set(set); keys.forEach((k) => (on ? next.add(k) : next.delete(k))); return next; });
  const groups = useMemo(() => {
    const by = new Map();
    (plan ?? []).forEach((row) => { if (!by.has(row.account)) by.set(row.account, []); by.get(row.account).push(row); });
    return [...by.entries()];
  }, [plan]);
  const picked = (plan ?? []).filter((r) => chosen.has(r.key));
  const sum = (key) => picked.reduce((total, r) => total + Number(r[key]), 0);
  const blocked = toOnec ? picked.filter((r) => r.to_1c && r.problems_1c.length).length : 0;
  const go = async () => {
    setBusy(true);
    setError("");
    try {
      onDone(await request("/api/bank/journal/register/", { method: "POST", body: { company, keys: [...chosen], dm: toDm, onec: toOnec } }), toOnec);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };
  return (
    <Dialog title="Înregistrează plățile" size="bank-register" onClose={onClose} footer={(
      <>
        <div className="register-where" role="group" aria-label="Unde">
          <button type="button" className={toDm ? "where on" : "where"} aria-pressed={toDm} onClick={() => setToDm((v) => !v)}>{toDm ? "✓ " : ""}În DM</button>
          <button type="button" className={toOnec ? "where on" : "where"} aria-pressed={toOnec} onClick={() => setToOnec((v) => !v)}>{toOnec ? "✓ " : ""}În 1C</button>
        </div>
        <span className="spacer" />
        <button type="button" onClick={onClose}>Anulează</button>
        <button type="button" className="primary" data-autofocus disabled={busy || !chosen.size || !(toDm || toOnec)} onClick={go}>
          {busy ? "Se înregistrează…" : `Înregistrează ${days1(chosen.size)}`}
        </button>
      </>
    )}>
      {error && <p className="error" role="alert">{error}</p>}
      {!plan ? <p className="muted">Se pregătește…</p> : !plan.length ? <p className="register-empty">Totul e înregistrat în DM și în 1C.</p> : (
        <>
          <div className="register-summary">
            <span><b>{days1(chosen.size)}</b> alese</span>
            <span className="positive">Intrări <b>{money(sum("in"))}</b></span>
            <span className="negative">Ieșiri <b>{money(sum("out"))}</b></span>
            {blocked > 0 && <span className="state warn">{blocked} nu pot pleca în 1C</span>}
          </div>
          {groups.map(([accountId, rows]) => {
            const card = cards.find((c) => c.id === accountId);
            const all = rows.every((r) => chosen.has(r.key));
            return (
              <section key={accountId} className="register-group">
                <header>
                  <label className="check"><input type="checkbox" checked={all} onChange={(e) => flip(rows.map((r) => r.key), e.target.checked)} />
                    <strong>{card ? accountLabel(card) : rows[0].account_name}</strong></label>
                  <span className="muted small">{days1(rows.length)}</span>
                </header>
                {rows.map((row) => (
                  <label key={row.key} className={`register-day ${chosen.has(row.key) ? "on" : ""}`}>
                    <input type="checkbox" checked={chosen.has(row.key)} onChange={(e) => flip([row.key], e.target.checked)} />
                    <span className="register-date">{day(row.date)}</span>
                    <span className="num positive">{Number(row.in) ? money(row.in) : ""}</span>
                    <span className="num negative">{Number(row.out) ? money(row.out) : ""}</span>
                    <span className="register-state">
                      {row.new ? <span className="state warn">{row.new} de ales</span> : row.to_dm ? <span className="state info">DM: {row.to_dm}</span> : <span className="state ok">în DM</span>}
                      {row.to_1c ? (row.problems_1c.length ? <span className="state warn" title={row.problems_1c.join("\n")}>{row.problems_1c[0]}</span>
                        : <span className="state info">1C: {row.to_1c}</span>) : <span className="state ok">în 1C</span>}
                    </span>
                  </label>
                ))}
              </section>
            );
          })}
        </>
      )}
    </Dialog>
  );
}

/* Extrasul unei zile, ca „Банковская выписка” din 1C: antetul, rândurile cu conturi și subconto, soldurile. */
function StatementDialog({ dayRow, lines, onecOnly, card, onOpenLine, onRegister, onClose }) {
  const total = (sign) => lines.filter((l) => l.state !== "ignored" && Math.sign(Number(l.amount)) === sign).reduce((s, l) => s + Math.abs(Number(l.amount)), 0);
  return (
    <Dialog title={`Extras bancar ${dayRow.onec_doc ? `nr. ${dayRow.onec_doc} ` : ""}din ${day(dayRow.date)}`} subtitle={`${accountLabel(card)} · cont 1C ${card?.onec_account || "242.1"} · ${dayRow.currency}`}
      size="bank-statement" onClose={onClose} footer={(
        <>
          <span className="statement-balances">
            <span>Sold inițial <b>{dayRow.opening === null ? "—" : money(dayRow.opening)}</b></span>
            <span className="positive">Intrări <b>{money(total(1))}</b></span>
            <span className="negative">Ieșiri <b>{money(total(-1))}</b></span>
            <span>Sold final <b>{dayRow.closing === null ? "—" : money(dayRow.closing)}</b></span>
            <span className="muted">1C <b>{dayRow.onec_closing === null ? "—" : money(dayRow.onec_closing)}</b></span>
          </span>
          <span className="spacer" />
          <button type="button" onClick={onRegister}>Înregistrează ziua</button>
          <button type="button" className="primary" data-autofocus onClick={onClose}>Închide</button>
        </>
      )}>
      <table className="statement-table">
        <thead><tr><th>N</th><th>Nr. plată</th><th>Cont 1C</th><th>Subconto 1</th><th>Subconto 2</th><th className="num">Intrare</th><th className="num">Ieșire</th><th>Flux</th><th>Destinația</th><th>Stare</th></tr></thead>
        <tbody>
          {lines.map((l, index) => {
            const [onecTitle, onecTone] = onecLabel(l);
            return (
              <tr key={l.id} className={l.state === "ignored" ? "muted" : ""} onDoubleClick={() => onOpenLine(l)} title="Dublu-clic deschide tranzacția">
                <td>{index + 1}</td><td>{l.number || "—"}</td><td>{l.corr_account || <span className="state warn">lipsă</span>}</td>
                <td>{l.partner_name || (l.sub_kind ? `${l.sub_kind} ${l.sub_code}` : <span className="muted">{l.counterparty}</span>)}</td>
                <td>{l.contract_name || ""}</td>
                <td className="num positive">{Number(l.amount) > 0 ? money(l.amount) : ""}</td>
                <td className="num negative">{Number(l.amount) < 0 ? money(-Number(l.amount)) : ""}</td>
                <td>{l.cashflow_code}</td>
                <td className="journal-note" title={l.purpose}>{l.purpose}</td>
                <td>
                  <span className={`state ${l.state === "posted" ? "ok" : l.state === "new" ? "warn" : "info"}`}>{STATE[l.state][0]}</span>
                  {onecTone && <span className={`state ${onecTone}`}>{onecTitle}</span>}
                </td>
              </tr>
            );
          })}
          {onecOnly.map((row) => (
            <tr key={`1c-${row.id}`} className="only-1c">
              <td>·</td><td>{row.number || "—"}</td><td>{row.corr_account}</td><td>{row.partner_name}</td><td></td>
              <td className="num positive">{Number(row.amount) > 0 ? money(row.amount) : ""}</td>
              <td className="num negative">{Number(row.amount) < 0 ? money(-Number(row.amount)) : ""}</td>
              <td></td><td className="journal-note" title={row.comment}>{row.comment}</td>
              <td><span className="state warn">{row.manual ? "scris în 1C" : "procesarea veche"}</span></td>
            </tr>
          ))}
          {!lines.length && !onecOnly.length && <tr><td colSpan="10" className="muted">Nicio tranzacție.</td></tr>}
        </tbody>
      </table>
    </Dialog>
  );
}

/* Extrasul perioadei, de tipărit sau salvat PDF, pentru comparația cu PDF-ul din maib. */
function PrintDialog({ account, from, to, title, onClose }) {
  const [html, setHtml] = useState("");
  const [error, setError] = useState("");
  const frame = useRef(null);
  useEffect(() => {
    requestHtml(`/api/bank/journal/print/?account=${account}&date_from=${from}&date_to=${to}`).then(setHtml).catch((e) => setError(e.message));
  }, [account, from, to]);
  return (
    <Dialog title={`Extras ${title}`} subtitle={`${day(from)} – ${day(to)}`} size="bank-print" onClose={onClose} footer={(
      <>
        <span className="spacer" />
        <button type="button" onClick={onClose}>Închide</button>
        <button type="button" className="primary" data-autofocus disabled={!html} onClick={() => frame.current.contentWindow.print()}>Salvează PDF</button>
      </>
    )}>
      {error && <p className="error" role="alert">{error}</p>}
      <iframe ref={frame} title="Extras" className="bank-print-frame" srcDoc={html} sandbox="allow-same-origin allow-modals" />
    </Dialog>
  );
}

/* Istoricul din 1C pe cont: extras cu extras, cu ce a venit din DM, din procesarea veche sau scris de mână. */
function History({ account }) {
  const [rows, setRows] = useState(null);
  useEffect(() => {
    setRows(null);
    request(`/api/bank/journal/history/?account=${account}&date_from=${daysAgo(120)}`).then(setRows).catch(() => setRows([]));
  }, [account]);
  return (
    <div className="scroll fill">
      <table>
        <thead><tr><th>Data</th><th>Extras 1C</th><th className="num">Intrări</th><th className="num">Ieșiri</th><th className="num">Sold 1C</th><th className="num">Sold maib</th><th>Rânduri</th></tr></thead>
        <tbody>
          {(rows ?? []).map((row) => (
            <tr key={row.date}>
              <td>{day(row.date)}</td><td>{row.document}</td>
              <td className="num positive">{row.in === null ? "—" : money(row.in)}</td>
              <td className="num negative">{row.out === null ? "—" : money(row.out)}</td>
              <td className="num">{row.balance === null ? "—" : money(row.balance)}</td>
              <td className={`num ${row.bank_balance !== null && row.balance !== null && row.bank_balance !== row.balance ? "warn-text" : ""}`}>{row.bank_balance === null ? "—" : money(row.bank_balance)}</td>
              <td>
                {row.from_dm > 0 && <span className="state ok">{row.from_dm} din DM</span>}
                {row.old_loader > 0 && <span className="state info">{row.old_loader} procesarea veche</span>}
                {row.manual > 0 && <span className="state warn">{row.manual} scrise în 1C</span>}
              </td>
            </tr>
          ))}
          {rows && !rows.length && <tr><td colSpan="7" className="muted">Niciun extras în 1C pe acest cont în ultimele 120 de zile.</td></tr>}
          {!rows && <tr><td colSpan="7" className="muted">Se încarcă…</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

/** Banca, DM si 1C arata aceeasi suma pe cont; un sold necitit nu se compara. */
export function balancesAgree(card) {
  const values = [card.bank?.balance, card.dm, card.onec?.balance].filter((value) => value != null).map(Number);
  return values.every((value) => value === values[0]);
}

export const dayState = (d, card) => {
  // Ziua dinaintea trecerii pe DM a ramas in 1C.
  if (d.closed) return ["", "rămasă în 1C"];
  if (d.new) return ["warn", `${d.new} de ales`];
  if (d.ready) return ["info", `${d.ready} gata`];
  // In 1C merge doar contul principal; celelalte conturi se tin numai in DM.
  if (card?.in_1c === false) return ["ok", "doar în DM"];
  if (d.lines - d.ignored > d.in1c) return ["info", "de trimis în 1C"];
  return ["ok", d.locked ? "închisă" : "în 1C"];
};
/* Ce scrie cand fila e goala: ce inseamna asta si ce poti face. */
export const EMPTY_VIEW = {
  new: "Nicio tranzacție de rezolvat în perioada aleasă. Apasă „Extrage extrasul” ca să aduci zilele noi din bancă.",
  ready: "Nicio zi gata de înregistrat. Zilele apar aici după ce alegi agentul și contul la fiecare tranzacție.",
  posted: "Nicio zi înregistrată în perioada aleasă. Schimbă perioada ca să vezi zilele mai vechi.",
};

export const VIEWS = [
  ["new", "De rezolvat", (d) => !d.closed && d.new > 0],
  ["ready", "Gata", (d) => !d.closed && !d.new && (d.ready > 0 || d.lines - d.ignored > d.in1c)],
  ["posted", "Înregistrate", (d) => d.closed || (!d.new && !d.ready && d.lines - d.ignored <= d.in1c)],
  ["only1c", "Doar în 1C", () => false],
];

function Transactions() {
  const refs = useRefs();
  const company = refs.companies[0]?.id;
  const partnerOptions = useMemo(() => refs.partners.map((p) => ({ value: p.id, label: p.name, hint: p.fiscal_code })), [refs.partners]);
  const expenses = refs.categories.filter((c) => c.kind === "expense");
  const [cards, setCards] = useState([]);
  const [account, setAccount] = useState(null);
  const [view, setView] = useState("new");
  const [history, setHistory] = useState(false);
  const [[from, to], setPeriod] = useState(() => [monthStart(), today()]);
  const [text, setText] = useState("");
  const [data, setData] = useState({ days: [], lines: [] });
  const [onecRows, setOnecRows] = useState([]);
  const [selected, setSelected] = useState(null);
  const [statement, setStatement] = useState(null);
  const [open, setOpen] = useState(null);
  const [registering, setRegistering] = useState(null);
  const [printing, setPrinting] = useState(false);
  const [report, setReport] = useState(null);
  const [onec, setOnec] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    const query = new URLSearchParams({ date_from: from, date_to: to, ...(account ? { account } : {}) });
    const [lines, accounts, only] = await Promise.all([
      request(`/api/bank/journal/lines/?${query}`),
      request(`/api/bank/journal/accounts/?company=${company ?? ""}`),
      request(`/api/bank/journal/onec-rows/?company=${company ?? ""}${account ? `&account=${account}` : ""}`),
    ]);
    setData(lines);
    setCards(accounts);
    setOnecRows(only);
    setOpen((current) => (current ? lines.lines.find((l) => l.id === current.id) ?? null : null));
  }, [account, company, from, to]);
  useEffect(() => { load().catch((e) => setError(e.message)); }, [load, refs.version]);
  useEffect(() => {
    if (!company) return;
    request(`/api/bank/journal/onec/?company=${company}`).then((state) => {
      setOnec(state);
      const oldest = state.oldest_pending ? String(state.oldest_pending).slice(0, 10) : "";
      if (oldest) setPeriod(([start, end]) => [oldest < start ? oldest : start, end]);
    }).catch(() => setOnec(null));
  }, [company]);

  const attempt = async (label, work) => {
    setBusy(label);
    setError("");
    setNotice("");
    try {
      await work();
    } catch (e) {
      setError(e.message);
    }
    setBusy("");
  };
  const waitJob = async (id) => {
    for (let i = 0; i < 800; i += 1) {
      await sleep(1500);
      const state = await request(`/api/bank/journal/onec/?company=${company}`);
      setOnec(state);
      if (state.job?.id === id && ["done", "error"].includes(state.job.state)) {
        if (state.job.state === "error") throw new Error(`1C: ${state.job.message}`);
        return state.job.result;
      }
    }
    throw new Error("Agentul 1C nu a răspuns. Verifică pe server că rulează.");
  };
  const runOnec = async (action, params = {}) => {
    const { id } = await request("/api/bank/journal/onec/", { method: "POST", body: { company, action, ...params } });
    return waitJob(id);
  };
  const extract = () => attempt("extract", async () => {
    let read = null;
    if (onec?.configured) read = await runOnec("read", { date_from: daysAgo(120), date_to: today() });
    const result = await request("/api/bank/journal/pull/", { method: "POST", body: { days: 3, date_from: from } });
    const fresh = result.reduce((sum, item) => sum + item.new, 0);
    const failed = result.filter((item) => item.error);
    const parts = [fresh ? `${fresh} tranzacții noi` : "Nimic nou în bancă"];
    if (read?.rows_only_in_1c) parts.push(`${read.rows_only_in_1c} rânduri doar în 1C`);
    if (failed.length) parts.push(`nu s-a putut: ${failed.map((f) => f.name).join(", ")}`);
    setNotice(parts.join(" · "));
    if (fresh) setView("new");
    await load();
  });
  const registered = (result) => attempt("register", async () => {
    setRegistering(null);
    if (result.job) setReport(await waitJob(result.job));
    if (result.posted) setNotice(`${result.posted} înregistrate în DM`);
    refs.bump();
    await load();
  });
  const learn = async (line, suggestion) => {
    const ok = await confirmAction({
      title: "Ține minte alegerea?",
      message: suggestion.by === "fiscal" ? `Plățile cu codul fiscal ${line.fiscal_code} vor primi aceleași alegeri.` : "Plățile cu un text asemănător vor primi aceleași alegeri.",
      confirm: "Ține minte", cancel: "Doar acum",
    });
    if (!ok) return;
    const result = await request(`/api/bank/lines/${line.id}/learn/`, { method: "POST", body: { by: suggestion.by } });
    setNotice(`Regulă salvată${result.changed ? ` · ${result.changed} rânduri completate` : ""}.`);
  };
  const newPartner = (line) => attempt("edit", async () => {
    const result = await request(`/api/bank/lines/${line.id}/partner/`, { method: "POST", body: { sfs: true } });
    setNotice(`Partener nou: ${result.partner_created}${result.others ? ` · încă ${result.others} rânduri` : ""}.`);
    refs.bump();
    await load();
  });
  const reopen = (d) => attempt("edit", async () => {
    if (!(await confirmAction({ title: `Redeschizi ${day(d.date)}?`, message: "Ziua se retrimite în 1C la următoarea înregistrare, fără dubluri.", confirm: "Redeschide" }))) return;
    await request("/api/bank/journal/day/reopen/", { method: "POST", body: { account: d.account, date: d.date } });
    await load();
  });
  const change = (line, patch) => attempt("edit", async () => {
    const updated = await request(`/api/bank/lines/${line.id}/`, { method: "PATCH", body: patch });
    if (updated.suggest_rule) await learn(updated, updated.suggest_rule);
    await load();
  });
  const take = (ids) => attempt("take", async () => {
    const result = await request("/api/bank/journal/onec-rows/", { method: "POST", body: { ids } });
    setNotice(`${result.taken} rânduri preluate în DM.`);
    refs.bump();
    await load();
  });

  const needle = text.trim().toLowerCase();
  const filter = VIEWS.find(([code]) => code === view)[2];
  const linesOf = (d) => data.lines.filter((l) => l.account === d.account && l.date === d.date);
  const days = data.days.filter(filter).filter((d) => !needle || linesOf(d).some((l) => `${l.number} ${l.counterparty} ${l.partner_name} ${l.purpose} ${l.fiscal_code}`.toLowerCase().includes(needle)));
  const counts = Object.fromEntries(VIEWS.map(([code, , test]) => [code, code === "only1c" ? onecRows.length : data.days.filter(test).length]));
  const picked = days.find((d) => `${d.account}|${d.date}` === selected);
  const cardOf = (id) => cards.find((c) => c.id === id);
  const pickedCard = cardOf(account);
  const totals = days.reduce((sum, d) => ({ in: sum.in + Number(d.in), out: sum.out + Number(d.out) }), { in: 0, out: 0 });

  useEffect(() => {
    const keys = (event) => {
      if (event.target.closest("input, select, textarea, .dialog")) return;
      if (event.key === "Enter" && picked) { event.preventDefault(); setStatement(picked); }
      if (["ArrowLeft", "ArrowRight"].includes(event.key) && cards.length) {
        event.preventDefault();
        const index = cards.findIndex((c) => c.id === account);
        const next = event.key === "ArrowRight" ? index + 1 : index - 1;
        setAccount(next < 0 || next >= cards.length ? null : cards[next].id);
      }
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [picked, cards, account]);
  const statementDay = statement && data.days.find((d) => d.account === statement.account && d.date === statement.date);

  return (
    <section className="content full journal bank-journal">
      <AccountCards cards={cards} current={account} onPick={(id) => { setAccount(id); setSelected(null); if (!id) setHistory(false); }} />
      <div className="tools">
        <button className="primary" disabled={Boolean(busy)} onClick={extract}>{busy === "extract" ? "Se extrage…" : "Extrage extrasul"}</button>
        <button disabled={Boolean(busy)} onClick={() => setRegistering({ preset: [] })}>{busy === "register" ? "1C lucrează…" : "Înregistrează plățile"}</button>
        {account && <button className={history ? "active" : ""} onClick={() => setHistory((h) => !h)}>Istoric 1C</button>}
        {account && <button onClick={() => setPrinting(true)}>Extras PDF</button>}
        <span className="sep" />
        <label className="row">De la<DateInput value={from} onChange={(e) => setPeriod([e.target.value, to])} /></label>
        <label className="row">până la<DateInput value={to} onChange={(e) => setPeriod([from, e.target.value])} /></label>
        <input type="search" aria-label="Caută" placeholder="Caută" value={text} onChange={(e) => setText(e.target.value)} />
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {history && account ? (
        <>
          <h3 className="bank-history-title">Istoric 1C · {accountLabel(pickedCard)}</h3>
          <History account={account} />
        </>
      ) : (
        <>
          <nav className="doc-tabs journal-tabs" aria-label="Stare">
            {VIEWS.map(([code, title]) => (
              <button key={code} type="button" className={view === code ? "active" : ""} onClick={() => { setView(code); setSelected(null); }}>
                {title}{counts[code] ? ` (${counts[code]})` : ""}
              </button>
            ))}
          </nav>
          {view === "only1c" ? (
            <div className="scroll fill">
              <table>
                <thead><tr><th>Data</th><th>Extras 1C</th><th>Nr.</th><th>Partener</th><th>Comentariu</th><th className="num">Intrare</th><th className="num">Ieșire</th><th>Cont 1C</th><th>Sursa</th><th className="num">
                  {onecRows.length > 0 && <button type="button" className="link" disabled={Boolean(busy)} onClick={() => take(onecRows.map((r) => r.id))}>Preia toate</button>}
                </th></tr></thead>
                <tbody>
                  {onecRows.map((row) => (
                    <tr key={row.id}>
                      <td>{day(row.date)}</td><td>{row.document}</td><td>{row.number || "—"}</td><td>{row.partner_name}</td>
                      <td className="journal-note" title={row.comment}>{row.comment}</td>
                      <td className="num positive">{Number(row.amount) > 0 ? money(row.amount) : ""}</td>
                      <td className="num negative">{Number(row.amount) < 0 ? money(-Number(row.amount)) : ""}</td>
                      <td>{row.corr_account}</td>
                      <td><span className={`state ${row.manual ? "warn" : "info"}`}>{row.manual ? "scris în 1C" : "procesarea veche"}</span></td>
                      <td className="num"><button type="button" className="link" disabled={Boolean(busy)} onClick={() => take([row.id])}>Preia în DM</button></td>
                    </tr>
                  ))}
                  {!onecRows.length && <tr><td colSpan="10" className="muted">În 1C nu e nimic fără pereche în DM.</td></tr>}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="scroll fill">
              <table className="bank-days-table">
                <thead>
                  <tr><th>Data</th><th>Cont</th><th>Extras 1C</th><th className="num">Rânduri</th><th className="num">Intrări</th><th className="num">Ieșiri</th><th className="num">Sold maib</th><th className="num">Sold 1C</th><th>Stare</th></tr>
                </thead>
                <tbody>
                  {days.map((d) => {
                    const key = `${d.account}|${d.date}`;
                    const [tone, label] = dayState(d, cardOf(d.account));
                    const differ = d.onec_match === false;
                    return (
                      <tr key={key} className={selected === key ? "picked" : ""} onClick={() => setSelected(key)} onDoubleClick={() => setStatement(d)}>
                        <td>{day(d.date)}</td>
                        <td>{accountLabel(cardOf(d.account)) || d.account_name}</td>
                        <td>{d.onec_doc || <span className="muted">—</span>}</td>
                        <td className="num">{d.lines - d.ignored}</td>
                        <td className="num positive">{Number(d.in) ? money(d.in) : ""}</td>
                        <td className="num negative">{Number(d.out) ? money(d.out) : ""}</td>
                        <td className={`num ${d.closing !== null && Number(d.closing) < 0 ? "negative" : ""}`}>{d.closing === null ? "—" : money(d.closing)}</td>
                        <td className={`num ${differ ? "warn-text" : ""}`} title={differ ? "Sold diferit de maib" : ""}>{d.onec_closing === null ? "—" : money(d.onec_closing)}</td>
                        <td>
                          <span className={`state ${tone}`}>{label}</span>
                          {d.mismatch && <span className="state warn">maib nelegat</span>}
                          {d.locked && <button type="button" className="link" onClick={(e) => { e.stopPropagation(); reopen(d); }}>Redeschide</button>}
                        </td>
                      </tr>
                    );
                  })}
                  {!days.length && <tr><td colSpan="9" className="muted">{EMPTY_VIEW[view] ?? "Nimic în perioada aleasă."}</td></tr>}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
      <footer className="totals">
        <span>{days.length} extrase</span>
        <span>Intrări <b>{money(totals.in)}</b> · Ieșiri <b>{money(totals.out)}</b></span>
        {onec?.job?.finished_at && <span className="muted">1C: {new Date(onec.job.finished_at).toLocaleString("ro-MD")}{onec.job.state === "error" ? " · eroare" : ""}</span>}
      </footer>
      <datalist id="bank-accounts-1c">{ACCOUNTS_1C.map(([code, title]) => <option key={code} value={code}>{title}</option>)}</datalist>
      {statementDay && !open && (
        <StatementDialog dayRow={statementDay} lines={linesOf(statementDay)} card={cardOf(statementDay.account)}
          onecOnly={onecRows.filter((r) => r.account === statementDay.account && String(r.date) === String(statementDay.date))}
          onOpenLine={setOpen} onClose={() => setStatement(null)}
          onRegister={() => { setStatement(null); setRegistering({ preset: [`${statementDay.account}|${statementDay.date}`] }); }} />
      )}
      {open && (
        <TransactionCard line={open} locked={data.days.some((d) => d.locked && d.account === open.account && d.date === open.date)}
          onChange={change} onNewPartner={newPartner} onClose={() => setOpen(null)} partnerOptions={partnerOptions} expenses={expenses}
          openDocument={refs.openDocument} />
      )}
      {registering && <RegisterDialog company={company} accounts={account ? [account] : []} cards={cards} preset={registering.preset}
        onClose={() => setRegistering(null)} onDone={registered} />}
      {printing && account && <PrintDialog account={account} from={from} to={to} title={accountLabel(pickedCard)} onClose={() => setPrinting(false)} />}
      {report && <SyncReport report={report} onClose={() => setReport(null)} />}
    </section>
  );
}

/* Jurnalul de bancă, regulile contabile și trecerea pe DM. Conturile sunt în Nomenclatoare, importul din fișier în Service. */
export function BankJournal({ tab: first = "journal" }) {
  const [tab, setTab] = useState(first);
  return (
    <div className="bank-hub">
      <nav className="doc-tabs" aria-label="Bancă">
        {HUB.map(([id, title]) => <button key={id} type="button" className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{title}</button>)}
      </nav>
      {tab === "journal" && <Transactions />}
      {tab === "rules" && <BankRules />}
      {tab === "cutover" && <Cutover />}
    </div>
  );
}
