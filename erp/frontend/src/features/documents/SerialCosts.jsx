import React, { useEffect, useRef, useState } from "react";
import { money, parseSerials } from "../../lib/format.js";
import { addSerial, pastedPairs, plusAll } from "./serialCosts.js";

/* Seriile randului cu costul fiecareia: scanezi seria, scrii costul, Enter si scanezi urmatoarea. Doua coloane lipite
   din Excel (serie, cost) intra deodata. La reevaluare se vede si costul de acum, iar costul nou se poate pune ca
   „+ sau − lei” pe toate seriile. */
export function SerialCosts({ serials, costs, price, current, editable, revalue, onChange }) {
  const numbers = parseSerials(serials ?? "");
  const scanBox = useRef(null);
  const costBoxes = useRef([]);
  const [scan, setScan] = useState("");
  const [plus, setPlus] = useState("");
  const [focusAt, setFocusAt] = useState(null);

  useEffect(() => {
    if (focusAt === null) return;
    costBoxes.current[focusAt]?.focus();
    costBoxes.current[focusAt]?.select();
    setFocusAt(null);
  }, [focusAt]);

  const add = (number) => {
    if (!number.trim()) return;
    const next = addSerial(serials, number);
    onChange({ serials: next.serials });
    setScan("");
    setFocusAt(next.index);
  };
  const paste = (event) => {
    const pairs = pastedPairs(event.clipboardData.getData("text"));
    if (!pairs) return;
    event.preventDefault();
    let text = serials ?? "";
    const next = { ...costs };
    for (const [number, cost] of pairs) {
      text = addSerial(text, number).serials;
      if (cost !== "") next[number] = cost;
    }
    onChange({ serials: text, costs: next });
  };
  const setCost = (number, value) => onChange({ costs: { ...costs, [number]: value } });
  const drop = (number) => {
    const next = { ...costs };
    delete next[number];
    onChange({ serials: numbers.filter((item) => item !== number).join("\n"), costs: next });
  };
  const blanks = numbers.filter((number) => !String(costs?.[number] ?? "").trim()).length;

  return (
    <div className="serial-costs">
      {editable && revalue && (
        <form className="serial-plus" onSubmit={(e) => { e.preventDefault(); onChange({ costs: { ...costs, ...plusAll(serials, current, plus) } }); setPlus(""); }}>
          <input aria-label="Lei de adăugat la costul de acum" type="number" step="0.01" placeholder="+ sau − lei" value={plus} onChange={(e) => setPlus(e.target.value)} />
          <button type="submit" disabled={!plus.trim()} title="Costul nou = costul de acum plus această sumă, pe toate seriile">Pe toate</button>
        </form>
      )}
      <table>
        <thead>
          <tr>
            <th>Serie</th>
            {/* Dupa inregistrare „acum” ar fi chiar costul nou, deci se vede doar pe ciorna. */}
            {revalue && editable && <th className="num" title="Costul de acum al seriei, cu TVA">Acum</th>}
            <th className="num" title={revalue ? "Costul nou, cu TVA" : "Costul acestei bucăți, cu TVA, ca prețul rândului"}>{revalue ? "Cost nou" : "Cost"}</th>
            {editable && <th aria-label="Șterge" />}
          </tr>
        </thead>
        <tbody>
          {numbers.map((number, index) => (
            <tr key={number}>
              <td className="code">{number}</td>
              {revalue && editable && <td className="num muted">{current?.[number] == null ? "—" : money(current[number])}</td>}
              <td>
                {editable ? (
                  <input
                    ref={(box) => { costBoxes.current[index] = box; }} aria-label={`Cost ${number}`} type="number" step="0.01" min="0"
                    placeholder={String(Number(revalue && current?.[number] != null ? current[number] : price) || 0)} value={costs?.[number] ?? ""} onChange={(e) => setCost(number, e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); scanBox.current?.focus(); } }}
                  />
                ) : <span className="num">{costs?.[number] ? money(costs[number]) : money(price)}</span>}
              </td>
              {editable && <td><button type="button" className="link" title="Scoate seria" onClick={() => drop(number)}>×</button></td>}
            </tr>
          ))}
        </tbody>
      </table>
      {editable && (
        <input
          ref={scanBox} aria-label="Scanează seria" placeholder="Scanează seria, apoi scrie costul" value={scan}
          onChange={(e) => setScan(e.target.value)} onPaste={paste}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(scan); } }}
        />
      )}
      {blanks > 0 && editable && (
        <p className="muted">
          {revalue
            ? `${blanks === 1 ? "O serie fără cost nou rămâne" : `${blanks} serii fără cost nou rămân`} la costul de acum.`
            : `${blanks === 1 ? "O serie fără cost ia" : `${blanks} serii fără cost iau`} prețul rândului (${money(price)}).`}
        </p>
      )}
      {editable && <p className="muted">Lipește din Excel două coloane: seria și costul.</p>}
    </div>
  );
}

/* Pe factura inregistrata: costul si marja fiecarei serii vandute. */
export function SerialMargins({ rows }) {
  if (!rows?.length) return null;
  return (
    <table className="serial-costs serial-margins" aria-label="Costul și marja pe serii">
      <thead><tr><th>Serie</th><th className="num">Cost</th><th className="num">Marjă</th></tr></thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.number}>
            <td className="code">{row.number}</td>
            <td className="num">{money(row.cost)}</td>
            <td className={`num ${Number(row.margin) < 0 ? "minus" : ""}`}>{money(row.margin)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
