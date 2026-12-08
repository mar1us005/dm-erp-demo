import React, { useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { canSee } from "../../layout/menus.js";
import { Dialog } from "../../components/Dialog.jsx";
import { Picker } from "../../components/Picker.jsx";
import { BankRates } from "../reports/BankRates.jsx";
import { RateTypes } from "./RateTypes.jsx";
import { rateText } from "../reports/rates.js";
import { correctionText, dayParts, dayTotals, dealerCell, flags, monthTitle, shiftMonth, sourceLabel, thisMonth } from "./ratesView.js";

const short = (date) => date.split("-").reverse().slice(0, 2).join(".");
/* Plus inseamna ca ii datoram dilerului mai mult in valuta (rosu); minus, mai putin (verde). */
const tone = (value) => (Number(value) < -0.004 ? "positive" : Number(value) > 0.004 ? "negative" : "");

/** Cursul unui diler: din raport (plin), preluat din ultima zi cu operatiuni (gri) sau estimat (≈, sters). */
function DealerRate({ entry }) {
  const cell = dealerCell(entry);
  return <td className={`num dealer-rate ${cell.tone}`} title={cell.title}>{cell.text}</td>;
}

function Legend() {
  return (
    <p className="muted rates-legend">
      <span className="dealer-rate report">17,6500</span> din raportul dilerului
      <span className="dealer-rate carried">17,6500</span> zi fără operațiuni, rămâne ultimul curs
      <span className="dealer-rate estimate">≈ 18,3800</span> estimare până vine raportul
    </p>
  );
}

function RateHead({ dealers, first, last }) {
  return (
    <thead>
      <tr>
        <th>{first}</th>
        <th className="num" title="Cursul oficial al Băncii Naționale; la el rămân documentele și 1C">BNM</th>
        <th className="num" title="Cursul la care maib îți cumpără valuta">maib cumpără</th>
        <th className="num" title="Cursul la care maib îți vinde valuta: cursul implicit la afișare și la prețurile în valută">maib vinde</th>
        <th className="num">Deghest cumpără</th><th className="num">Deghest vinde</th>
        {dealers.map((d) => <th key={d.partner} className="num dealer-head" title={`Cursul dilerului ${d.name}, din raportul lui`}>{d.label}</th>)}
        <th className="num" title="Media cursului BNM din ultimele 12 luni">Media 12 luni</th>
        {last && <th className="num" title="Cu cât se schimbă soldul în valută cu dilerii">{last}</th>}
      </tr>
    </thead>
  );
}

function RateCells({ cell, dealers }) {
  return (
    <>
      <td className="num">{rateText(cell.bnm, 4)}</td>
      <td className="num">{rateText(cell.maib_buy)}</td>
      <td className="num rate-default" title="Cursul implicit">{rateText(cell.maib_sell)}</td>
      <td className="num">{rateText(cell.deghest_buy)}</td>
      <td className="num">{rateText(cell.deghest_sell)}</td>
      {dealers.map((d) => <DealerRate key={d.partner} entry={cell.dealers?.[d.partner]} />)}
      <td className="num muted">{rateText(cell.avg12, 4)}</td>
    </>
  );
}

/** Documentele dilerilor cu cele doua cursuri si corectia din soldul in valuta. */
function Corrections({ rows, withDate, onOpen }) {
  return (
    <table className="rates-docs">
      <thead>
        <tr>
          {withDate && <th>Ziua</th>}<th>Diler</th><th>Document</th><th className="num">Lei</th>
          <th className="num" title="maib vinde; BNM când lipsește">Curs implicit</th><th className="num">În valută</th>
          <th className="num">Cursul dilerului</th><th className="num">În valută</th>
          <th className="num" title="Cu cât se schimbă soldul în valută cu dilerul">Corecție</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.document} onDoubleClick={() => onOpen(row)} title="Dublu clic deschide documentul">
            {withDate && <td>{short(row.date)}</td>}
            <td>{row.label}</td><td>{row.title}</td><td className="num">{money(row.lei)}</td>
            <td className="num">{rateText(row.ref_rate, 4)}{row.ref_source === "bnm" && <span className="tag tiny">BNM</span>}</td>
            <td className="num muted">{row.amount_ref == null ? "—" : money(row.amount_ref)}</td>
            <td className="num">{rateText(row.rate, 4)}<span className={`tag tiny ${row.source === "agent" ? "ok" : ""}`}>{sourceLabel(row.source)}</span></td>
            <td className="num">{row.amount == null ? "—" : money(row.amount)}</td>
            <td className={`num strong ${tone(row.correction)}`}>{correctionText(row.correction, row.currency)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Signals({ signals, withDate }) {
  if (!signals.length) return null;
  return (
    <ul className="rates-signals" aria-label="De verificat">
      {signals.map((signal, index) => (
        <li key={index}>{withDate && <span className="muted">{short(signal.date)}</span>}<strong>{signal.label}</strong>{signal.text}</li>
      ))}
    </ul>
  );
}

/** Dilerii cu curs propriu: agentul si numele scurt din capul coloanei. Cursul nu se scrie aici: vine din raport. */
function DealersDialog({ dealers, partners, onClose, onSaved }) {
  const [rows, setRows] = useState(dealers.map((d) => ({ partner: d.partner, label: d.label })));
  const [problem, setProblem] = useState("");
  const [dirty, setDirty] = useState(false);
  const options = partners.map((p) => ({ value: p.id, label: p.name, hint: p.fiscal_code }));
  const change = (index, patch) => {
    setRows(rows.map((row, i) => (i === index ? { ...row, ...patch } : row)));
    setDirty(true);
  };
  const save = async () => {
    try {
      setProblem("");
      await request("/api/rates/dealers/", { method: "PUT", body: rows.filter((row) => row.partner) });
      onSaved();
    } catch (e) {
      setProblem(e.message);
    }
  };
  return (
    <Dialog
      title="Dilerii cu curs propriu" subtitle="Fiecare primește o coloană în tabelul de cursuri." onClose={onClose} dirty={dirty}
      footer={<><button type="button" onClick={onClose}>Renunță</button><button type="button" className="primary" onClick={save}>Salvează</button></>}
    >
      <div className="dealer-rows">
        {rows.map((row, index) => (
          <div key={index} className="dealer-row">
            <Picker label="Agentul" options={options} value={row.partner} placeholder="Alege agentul" onChange={(value) => change(index, { partner: value })} />
            <input aria-label="Numele scurt" placeholder="Nume scurt, de ex. Accent" maxLength="20" value={row.label} onChange={(e) => change(index, { label: e.target.value })} />
            <button type="button" className="link danger" onClick={() => { setRows(rows.filter((_, i) => i !== index)); setDirty(true); }}>Scoate</button>
          </div>
        ))}
        {!rows.length && <p className="muted">Niciun diler ales.</p>}
        {rows.length < 6 && <button type="button" data-autofocus onClick={() => { setRows([...rows, { partner: "", label: "" }]); setDirty(true); }}>Adaugă diler</button>}
      </div>
      {problem && <p className="error" role="alert">{problem}</p>}
      <p className="muted">
        Cursul dilerului nu se scrie de mână. Se completează singur, pe fiecare zi, din raportul lui încărcat la
        „Verificare cu agenții (valută)”, și se aplică documentelor lui din acea zi, în soldul în valută.
      </p>
    </Dialog>
  );
}

const TABS = [["day", "Pe zi"], ["currency", "Pe valută"], ["banks", "Bănci"], ["corrections", "Corecții de curs"], ["types", "Tipuri de curs"]];

/**
 * Nomenclatoare → Cursuri valutare. Zilele lunii in stanga, cursurile zilei in dreapta: BNM (oficial), maib
 * (implicit), Deghest si cursul fiecarui diler, completat singur din raportul lui. „Pe valută” arata luna
 * intreaga pentru o valuta, „Bănci” toate bancile zilei, iar „Corecții de curs” ce schimba cursul dilerilor.
 */
export function Rates() {
  const refs = useRefs();
  const seesMoney = Boolean(refs.me?.areas) && canSee(refs.me, "treasury");
  const [month, setMonth] = useState(thisMonth());
  const [tab, setTab] = useState("day");
  const [picked, setPicked] = useState("");
  const [code, setCode] = useState("USD");
  const [version, setVersion] = useState(0);
  const [editing, setEditing] = useState(false);
  const { rows: data, error } = useList(`/api/rates/month/?month=${month}`, version);
  const ready = data?.month === month;
  const days = ready ? data.days : [];
  const dealers = ready ? data.dealers : [];
  const codes = data?.codes ?? ["USD", "EUR"];
  const signals = ready ? data.signals : [];
  const corrections = ready ? data.corrections ?? [] : [];
  const day = days.find((item) => item.date === picked) ?? days[days.length - 1];
  const current = month >= thisMonth();
  const go = (step) => { setMonth(shiftMonth(month, step)); setPicked(""); };
  const openDoc = (row) => refs.openDocument(row.doc_type, row.document);
  const tabs = TABS.filter(([key]) => key !== "corrections" || seesMoney);
  const dayRows = day ? corrections.filter((row) => row.date === day.date) : [];
  const daySignals = day ? signals.filter((signal) => signal.date === day.date) : [];

  return (
    <section className="content full rates">
      <div className="tools">
        <div className="month-step" role="group" aria-label="Luna">
          <button type="button" aria-label="Luna dinainte" onClick={() => go(-1)}>‹</button>
          <strong>{monthTitle(month)}</strong>
          <button type="button" aria-label="Luna următoare" disabled={current} onClick={() => go(1)}>›</button>
        </div>
        {!current && <button type="button" onClick={() => { setMonth(thisMonth()); setPicked(""); }}>Luna curentă</button>}
        <nav className="doc-tabs" aria-label="Cursuri valutare">
          {tabs.map(([key, title]) => (
            <button key={key} type="button" className={tab === key ? "active" : ""} onClick={() => setTab(key)}>
              {title}{key === "corrections" && signals.length > 0 && <span className="tag tiny warn">{signals.length}</span>}
            </button>
          ))}
        </nav>
        {seesMoney && <span className="tools-end">
          <button type="button" onClick={refs.actions.agentReconcile} title="Cursul dilerului vine din raportul lui">Încarcă raportul dilerului</button>
          <button type="button" onClick={() => setEditing(true)}>Dileri</button>
        </span>}
      </div>
      {error && <p className="error" role="alert">{error}</p>}

      {tab === "types" && <div className="scroll fill"><RateTypes canEdit={refs.me?.role === "admin"} /></div>}

      {tab === "day" && (
        <div className="rates-day">
          <ul className="rates-days" aria-label="Zilele lunii">
            {[...days].reverse().map((item) => {
              const parts = dayParts(item.date);
              const mark = flags(item, signals);
              return (
                <li key={item.date}>
                  <button type="button" className={`${item.date === day?.date ? "active" : ""} ${parts.weekend ? "weekend" : ""}`} onClick={() => setPicked(item.date)}>
                    <span className="day-number">{parts.day}</span><span className="day-week">{parts.week}</span>
                    <span className="day-rate" title="USD la maib (vinde); BNM când lipsește">{rateText(item.rates.USD.maib_sell ?? item.rates.USD.bnm)}</span>
                    <span className="day-marks">
                      {mark.report && <i className="mark report" title="Zi cu operațiuni în raportul unui diler" />}
                      {mark.signals > 0 && <i className="mark check" title={`${mark.signals} de verificat`} />}
                    </span>
                  </button>
                </li>
              );
            })}
            {ready && !days.length && <li className="muted">Luna încă n-a început.</li>}
          </ul>
          {day && (
            <div className="rates-detail">
              <h3>{dayParts(day.date).full}</h3>
              <div className="scroll">
                <table className="rates-table">
                  <RateHead dealers={dealers} first="Valuta" />
                  <tbody>
                    {codes.map((item) => <tr key={item}><td className="strong">{item}</td><RateCells cell={day.rates[item]} dealers={dealers} /></tr>)}
                  </tbody>
                </table>
              </div>
              {dealers.length > 0 ? <Legend /> : (
                <p className="muted rates-legend">
                  Niciun diler cu curs propriu. {seesMoney && <button type="button" className="link" onClick={() => setEditing(true)}>Alege dilerii</button>}
                </p>
              )}
              {seesMoney && dealers.length > 0 && (
                <>
                  <h4>
                    Documentele dilerilor din această zi
                    {dayTotals(day.corrections).map(([currency, value]) => (
                      <span key={currency} className={`rates-sum ${tone(value)}`}>corecție {correctionText(value, currency)}</span>
                    ))}
                  </h4>
                  <Signals signals={daySignals} />
                  {dayRows.length > 0
                    ? <div className="scroll"><Corrections rows={dayRows} onOpen={openDoc} /></div>
                    : <p className="muted">În această zi nu sunt documente ale dilerilor.</p>}
                </>
              )}
              <p className="muted list-foot">
                Fiecare document în valută ține tipul lui de curs, ales din „Tipuri de curs”; în 1C pleacă doar sumele în lei.
                Cursul dilerului se calculează pe fiecare zi din bilanțul lui.
              </p>
            </div>
          )}
        </div>
      )}

      {tab === "currency" && (
        <>
          <div className="tools sub">
            {codes.map((item) => <button key={item} type="button" className="toggle" aria-pressed={code === item} onClick={() => setCode(item)}>{item}</button>)}
            <span className="muted">Un clic pe o zi o deschide în „Pe zi”.</span>
          </div>
          <div className="scroll fill">
            <table className="rates-table by-day">
              <RateHead dealers={dealers} first="Ziua" last={seesMoney && dealers.length ? "Corecție" : ""} />
              <tbody>
                {days.map((item) => {
                  const parts = dayParts(item.date);
                  return (
                    <tr key={item.date} className={parts.weekend ? "weekend" : ""} onClick={() => { setPicked(item.date); setTab("day"); }}>
                      <td>{short(item.date)} <span className="muted">{parts.week}</span></td>
                      <RateCells cell={item.rates[code]} dealers={dealers} />
                      {seesMoney && dealers.length > 0 && (
                        <td className={`num ${tone(item.corrections?.[code])}`}>{item.corrections?.[code] == null ? "" : correctionText(item.corrections[code], code)}</td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
              {ready && days.length > 0 && (
                <tfoot>
                  <tr>
                    <td>Media lunii</td>
                    <td className="num">{rateText(data.summary[code].bnm, 4)}</td>
                    <td className="num">{rateText(data.summary[code].maib_buy)}</td><td className="num">{rateText(data.summary[code].maib_sell)}</td>
                    <td className="num">{rateText(data.summary[code].deghest_buy)}</td><td className="num">{rateText(data.summary[code].deghest_sell)}</td>
                    {dealers.map((d) => (
                      <td key={d.partner} className="num" title="Media zilelor cu operațiuni în raport">{rateText(data.summary[code].dealers[d.partner], 4)}</td>
                    ))}
                    <td />
                    {seesMoney && dealers.length > 0 && (
                      <td className="num" title="Totalul corecțiilor din lună">{data.totals.filter((t) => t.currency === code).length
                        ? correctionText(data.totals.filter((t) => t.currency === code).reduce((sum, t) => sum + Number(t.correction), 0), code) : ""}</td>
                    )}
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
        </>
      )}

      {tab === "banks" && <BankRates key={day?.date ?? "last"} embedded day={day?.date ?? ""} />}

      {tab === "corrections" && seesMoney && (
        <div className="rates-corrections">
          <div className="rates-totals">
            {data?.totals?.map((total) => (
              <article key={`${total.partner}-${total.currency}`}>
                <h4>{total.label} <span className="muted">{total.currency}</span></h4>
                <p className={`big ${tone(total.correction)}`}>{correctionText(total.correction, total.currency)}</p>
                <dl>
                  <dt>Documente</dt><dd>{total.count}</dd>
                  <dt>În lei</dt><dd>{money(total.lei)}</dd>
                  <dt>La cursul implicit</dt><dd>{money(total.amount_ref)} {total.currency}</dd>
                  <dt>La cursul dilerului</dt><dd>{money(total.amount)} {total.currency}</dd>
                </dl>
              </article>
            ))}
          </div>
          <p className="muted">
            Corecția arată cu cât se schimbă soldul în valută cu dilerul când documentele lui se socotesc la cursul lui din acea zi,
            nu la cursul implicit (maib „vinde”; BNM când lipsește). Plus: îi datorăm mai multă valută; minus: mai puțină.
            Se calculează singură, pe fiecare zi; sumele în lei și 1C nu se schimbă.
          </p>
          <Signals signals={signals} withDate />
          {corrections.length > 0
            ? <div className="scroll fill"><Corrections rows={corrections} withDate onOpen={openDoc} /></div>
            : <p className="muted">{dealers.length ? `În ${monthTitle(month)} nu sunt documente ale dilerilor.` : "Alege întâi dilerii cu curs propriu (butonul Dileri)."}</p>}
        </div>
      )}

      {editing && <DealersDialog dealers={dealers} partners={refs.partners} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); setVersion((v) => v + 1); }} />}
    </section>
  );
}
