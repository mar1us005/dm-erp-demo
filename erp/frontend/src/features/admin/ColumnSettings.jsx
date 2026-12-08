import React, { useEffect, useRef, useState } from "react";
import { request } from "../../lib/api.js";
import { LISTS, ROUNDING, SHOW, TEMPLATES, compile, example, moveColumn, newColumn, readable, setDealerRates, showProblem, suggestShow, variablesFor } from "../../lib/columns.js";

const OPERATIONS = [["+", "+", "plus"], ["-", "−", "minus"], ["*", "×", "înmulțit cu"], ["/", "÷", "împărțit la"], ["(", "(", "paranteză deschisă"], [")", ")", "paranteză închisă"]];
const SAMPLES = { products: "/api/products/?stock=1&onec=1", partners: "/api/partners/?balance=1&onec=1" };
/* Oferta nu are o lista de unde sa luam randuri: exemplul foloseste un rand inchipuit, cu cifre rotunde. */
const QUOTE_SAMPLE = [{ qty: 2, list_price: 2899, price: 2700, sum: 5400, market: 2899, stock: 3, cost: 2300, profit: 800, onec_qty: 3 }];
const listTitle = (code) => LISTS.find(([key]) => key === code)?.[1] ?? code;
const showTitle = (column) => {
  const title = SHOW[column.list].find(([key]) => key === column.show)?.[1] ?? "";
  return title.charAt(0).toLowerCase() + title.slice(1);
};

/**
 * Setari afisare → Coloane: coloanele proprii din listele de produse si de parteneri.
 * Sus e lista lor, citita ca o propozitie; jos se editeaza cea aleasa, cu formula construita din butoane,
 * regula „cand se vede” propusa singura si un exemplu calculat pe un rand adevarat.
 */
export function ColumnSettings({ columns, onChange }) {
  const [current, setCurrent] = useState(columns[0]?.id ?? null);
  // Regula „cand se vede” urmeaza formula pana cand omul o alege de mana.
  const [chosen, setChosen] = useState(() => new Set(columns.map((column) => column.id)));
  const [samples, setSamples] = useState({});
  const [rates, setRates] = useState({});
  const formulaInput = useRef(null);
  const active = columns.find((column) => column.id === current) ?? null;

  // Randuri adevarate pentru exemplu: se aduc o singura data, doar pentru lista coloanei editate.
  const list = active?.list;
  useEffect(() => {
    if (!list || samples[list]) return;
    if (!SAMPLES[list]) { setSamples((all) => ({ ...all, [list]: QUOTE_SAMPLE })); return; }
    request(SAMPLES[list]).then((rows) => setSamples((all) => ({ ...all, [list]: rows }))).catch(() => setSamples((all) => ({ ...all, [list]: [] })));
  }, [list, samples]);
  useEffect(() => { request("/api/rates/").then((data) => { setDealerRates(data.dealers); setRates(data.rates ?? {}); }).catch(() => {}); }, []);

  const change = (id, patch) => onChange(columns.map((column) => {
    if (column.id !== id) return column;
    const next = { ...column, ...patch };
    if ("formula" in patch && !chosen.has(id)) next.show = suggestShow(next.formula, next.list);
    return next;
  }));
  const add = (target, template = null) => {
    const column = newColumn(target, columns, template);
    onChange([...columns, column]);
    setCurrent(column.id);
  };
  const remove = (id) => {
    onChange(columns.filter((column) => column.id !== id));
    if (current === id) setCurrent(null);
  };
  const insert = (text) => {
    const formula = active.formula.trimEnd();
    change(active.id, { formula: formula ? `${formula} ${text}` : text });
    formulaInput.current?.focus();
  };
  const pickShow = (value) => {
    setChosen((set) => new Set(set).add(active.id));
    onChange(columns.map((column) => (column.id === active.id ? { ...column, show: value } : column)));
  };

  const names = active ? variablesFor(active.list).map((v) => v.name) : [];
  const checked = active?.formula.trim() ? compile(active.formula, names) : null;
  const problem = active && checked && !checked.error ? showProblem(active) : "";
  const sample = active && checked && !checked.error ? example(active, samples[active.list] ?? [], rates) : null;

  return (
    <section className="column-settings" aria-label="Coloane proprii">
      <p className="muted">O coloană proprie arată, pe fiecare rând al listei, un număr calculat de tine din valorile rândului.</p>

      {columns.length > 0 && (
        <ul className="column-list" aria-label="Coloanele tale">
          {columns.map((column) => {
            const bad = !column.title.trim() || !column.formula.trim() || compile(column.formula, variablesFor(column.list, column.formula).map((v) => v.name)).error;
            return (
              <li key={column.id} className={column.id === current ? "current" : ""}>
                <div className="column-text">
                  <strong>{column.title.trim() || "Coloană fără nume"}</strong>
                  <span>
                    {listTitle(column.list)} · {showTitle(column)} · {column.formula.trim() ? readable(column.formula, column.list) : "fără formulă"}
                    {bad && <span className="tag error">de corectat</span>}
                    {!bad && showProblem(column) && <span className="tag warn">poate rămâne goală</span>}
                  </span>
                </div>
                <button type="button" className="arrow" aria-label={`Mută „${column.title}” mai sus`} title="Mai sus în listă" onClick={() => onChange(moveColumn(columns, column.id, -1))}>↑</button>
                <button type="button" className="arrow" aria-label={`Mută „${column.title}” mai jos`} title="Mai jos în listă" onClick={() => onChange(moveColumn(columns, column.id, 1))}>↓</button>
                {column.id !== current && <button type="button" className="link" onClick={() => setCurrent(column.id)}>Modifică</button>}
                <button type="button" className="link danger" onClick={() => remove(column.id)}>Șterge</button>
              </li>
            );
          })}
        </ul>
      )}

      {active && (
        <div className="column-editor">
          <label>Denumirea coloanei
            <input data-autofocus value={active.title} maxLength={40} placeholder="Cost dolari" onChange={(e) => change(active.id, { title: e.target.value })} />
          </label>
          <label>În ce listă
            <select value={active.list} onChange={(e) => { setChosen((set) => { const next = new Set(set); next.delete(active.id); return next; }); onChange(columns.map((column) => (column.id === active.id ? { ...column, list: e.target.value, formula: "", show: "always" } : column))); }}>
              {LISTS.map(([code, title]) => <option key={code} value={code}>{title}</option>)}
            </select>
          </label>

          <label className="wide">Formula
            <input
              ref={formulaInput} value={active.formula} maxLength={200} placeholder="apasă valorile și operațiile de mai jos" spellCheck={false}
              aria-invalid={Boolean(checked?.error)} onChange={(e) => change(active.id, { formula: e.target.value })}
            />
          </label>
          <div className="column-keys" role="group" aria-label="Valori și operații">
            {variablesFor(active.list).map((variable) => (
              <button key={variable.name} type="button" className="chip" title={`${variable.title} (în formulă: ${variable.name})`} onClick={() => insert(variable.name)}>{variable.label}</button>
            ))}
            <span className="gap" aria-hidden="true" />
            {OPERATIONS.map(([text, sign, title]) => <button key={text} type="button" className="op" aria-label={title} title={title} onClick={() => insert(text)}>{sign}</button>)}
          </div>
          {checked?.error && <p className="error" role="alert">{checked.error}</p>}
          {checked && !checked.error && <p className="column-reads">Se citește: <b>{readable(active.formula, active.list)}</b></p>}
          {!active.title.trim() && checked && !checked.error && <p className="error" role="alert">Dă-i coloanei o denumire.</p>}

          <label>Când se vede
            <select value={active.show} onChange={(e) => pickShow(e.target.value)}>
              {SHOW[active.list].map(([code, title]) => <option key={code} value={code}>{title}</option>)}
            </select>
          </label>
          <label>Rotunjire
            <select value={active.digits} onChange={(e) => change(active.id, { digits: Number(e.target.value) })}>
              {ROUNDING.map(([digits, title]) => <option key={digits} value={digits}>{title}</option>)}
            </select>
          </label>
          {problem && (
            <p className="column-warn" role="status">
              {problem}{" "}
              <button type="button" className="link" onClick={() => pickShow(suggestShow(active.formula, active.list))}>Alege potrivit</button>
            </p>
          )}
          {checked && !checked.error && (
            <p className="column-example">
              {sample
                ? <>Exemplu: <b>{sample.name}</b>, {sample.parts.join(", ")} → <b>{sample.result}</b></>
                : samples[active.list] ? "Niciun rând nu are încă toate valorile din formulă, deci nu pot arăta un exemplu." : "Caut un exemplu…"}
            </p>
          )}
        </div>
      )}

      <div className="column-add">
        {LISTS.map(([code, title]) => (
          <div key={code}>
            <span className="display-label">{title}:</span>
            <button type="button" onClick={() => add(code)}>Coloană nouă</button>
            {TEMPLATES[code].map((template) => (
              <button key={template.title} type="button" className="chip" title={readable(template.formula, code)} onClick={() => add(code, template)}>{template.title}</button>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}
