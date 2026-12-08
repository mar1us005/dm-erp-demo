import React, { useEffect, useState } from "react";
import { DEFAULT_KEYS, KEY_ACTIONS, RESERVED, comboOf, keyLabel, usable } from "../../lib/keys.js";

/** Problema unei combinatii noi pentru actiunea data, sau "" daca se poate folosi. */
export function comboProblem(keys, id, combo) {
  if (!combo) return "";
  if (RESERVED.has(combo)) return `${keyLabel(combo)} e a browserului sau a ferestrelor.`;
  if (!usable(combo)) return "Folosește Ctrl, Alt sau Shift împreună cu o literă sau cifră (ori F4, F7, F8, F10).";
  const other = KEY_ACTIONS.find(([action]) => action !== id && keys[action] === combo);
  return other ? `${keyLabel(combo)} e deja la „${other[1]}”.` : "";
}

/** Fila „Taste”: combinatia fiecarei actiuni. „Schimbă” asteapta noua combinatie; Esc renunta. */
export function KeySettings({ keys, onChange }) {
  const [listening, setListening] = useState(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    if (!listening) return undefined;
    // Ascultam inaintea ferestrei si a aplicatiei, ca tasta apasata sa nu porneasca nimic altceva.
    const capture = (event) => {
      event.preventDefault();
      event.stopImmediatePropagation();
      if (event.key === "Escape") { setListening(null); return; }
      const combo = comboOf(event);
      if (!combo) return;
      const issue = comboProblem(keys, listening, combo);
      setProblem(issue);
      if (!issue) {
        onChange({ ...keys, [listening]: combo });
        setListening(null);
      }
    };
    window.addEventListener("keydown", capture, true);
    return () => window.removeEventListener("keydown", capture, true);
  }, [listening, keys, onChange]);

  return (
    <div className="key-settings">
      {problem && <p className="error" role="alert">{problem}</p>}
      <table>
        <thead><tr><th>Acțiune</th><th>Combinație</th><th /></tr></thead>
        <tbody>
          {KEY_ACTIONS.map(([id, title]) => (
            <tr key={id} className={listening === id ? "picked" : ""}>
              <td>{title}</td>
              <td>{listening === id ? <span className="muted">Apasă noua combinație… (Esc renunță)</span> : keys[id] ? <kbd className="key">{keyLabel(keys[id])}</kbd> : <span className="muted">—</span>}</td>
              <td className="num key-actions">
                <button type="button" className="link" onClick={() => { setProblem(""); setListening(id); }}>Schimbă</button>
                {keys[id] && <button type="button" className="link" onClick={() => onChange({ ...keys, [id]: "" })}>Fără</button>}
                {keys[id] !== DEFAULT_KEYS[id] && <button type="button" className="link" onClick={() => {
                  const issue = comboProblem(keys, id, DEFAULT_KEYS[id]);
                  setProblem(issue);
                  if (!issue) onChange({ ...keys, [id]: DEFAULT_KEYS[id] });
                }}>Implicit</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
