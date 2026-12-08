import { DateInput } from "../../components/DateInput.jsx";
import React, { useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";
import { canSee } from "../../layout/menus.js";
import { isBest, rateText, readAt } from "./rates.js";

const KINDS = { bank: "Bancă", csv: "Casă de schimb" };
const today = () => new Date().toISOString().slice(0, 10);

/**
 * Fila „Bănci” din Cursuri valutare: cursul oficial BNM si cursurile de cumparare si vanzare ale bancilor si ale
 * casei de schimb Deghest, pentru EUR si USD. Agentul le citeste din ora in ora din tabelul public curs.md.
 * `day` e ziua aleasa in ecranul de cursuri; fara ea se arata ultima zi citita.
 */
export function BankRates({ day: startDay = "", embedded = false }) {
  const refs = useRefs();
  const [day, setDay] = useState(startDay);
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const { rows: data, error } = useList(`/api/rates/banks/${day ? `?date=${day}` : ""}`, version);
  const codes = data?.codes ?? [];
  const rows = data?.rows ?? [];
  const canRefresh = Boolean(refs.me?.areas) && canSee(refs.me, "treasury");
  const refresh = async () => {
    try {
      setBusy(true);
      setProblem("");
      await request("/api/rates/banks/", { method: "POST" });
      setDay("");
      setVersion((v) => v + 1);
    } catch (e) {
      setProblem(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className={embedded ? "bank-rates embedded" : "content full bank-rates"}>
      <div className="tools">
        <label className="row">Ziua<DateInput max={today()} value={day || data?.date || ""} onChange={(e) => setDay(e.target.value)} /></label>
        {day && <button type="button" onClick={() => setDay("")}>Ultima zi citită</button>}
        {canRefresh && <button type="button" className="primary" onClick={refresh}>{busy ? "Se citește…" : "Citește acum"}</button>}
        {data?.fetched_at && <span className="muted">Citit la {readAt(data.fetched_at)} de pe curs.md</span>}
      </div>
      {(error || problem) && <p className="error" role="alert">{error || problem}</p>}
      <div className="scroll fill">
        <table>
          <thead>
            <tr>
              <th rowSpan="2">Denumire</th><th rowSpan="2">Tip</th>
              {codes.map((code) => <th key={code} colSpan="2" className="num rate-head">{code}</th>)}
            </tr>
            <tr>{codes.map((code) => <React.Fragment key={code}><th className="num">cumpără</th><th className="num">vinde</th></React.Fragment>)}</tr>
          </thead>
          <tbody>
            {Boolean(Object.keys(data?.bnm ?? {}).length) && (
              <tr className="rate-bnm">
                <td>Banca Națională a Moldovei</td><td>curs oficial</td>
                {codes.map((code) => <td key={code} colSpan="2" className="num">{rateText(data.bnm[code], 4)}</td>)}
              </tr>
            )}
            {rows.map((row) => (
              <tr key={row.name}>
                <td>{row.name}</td><td className="muted">{KINDS[row.kind] ?? row.kind}</td>
                {codes.map((code) => {
                  const rate = row.rates[code] ?? {};
                  return (
                    <React.Fragment key={code}>
                      <td className={`num ${isBest(rate.buy, data.best[code]?.buy) ? "rate-best" : ""}`}>{rateText(rate.buy)}</td>
                      <td className={`num ${isBest(rate.sell, data.best[code]?.sell) ? "rate-best" : ""}`}>{rateText(rate.sell)}</td>
                    </React.Fragment>
                  );
                })}
              </tr>
            ))}
            {!rows.length && <tr><td colSpan={2 + codes.length * 2} className="muted">Pentru această zi nu sunt cursuri citite.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="muted list-foot">
        „Cumpără” e cursul la care banca îți ia valuta, „vinde” cel la care ți-o dă. Marcat: cel mai bun pentru tine, adică cine cumpără
        cel mai scump și cine vinde cel mai ieftin. Cursurile sunt cele pentru numerar publicate pe curs.md și se citesc din oră în oră.
      </p>
    </section>
  );
}
