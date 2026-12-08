import React, { useEffect, useState } from "react";
import { request } from "../../lib/api.js";
import { rateText } from "../reports/rates.js";
import { moveRow } from "./rateTypes.js";

const CONTRACTS = [["", "orice contract"], ["bank", "contract prin bancă"], ["cash", "contract pe numerar"]];
const ORIGIN = { bnm: "Banca Națională", bank: "curs.md", dealer: "bilanțul dilerului" };

/**
 * Cursuri valutare → „Tipuri de curs”. Sus: nomenclatorul (se completeaza singur din BNM, curs.md si bilanturile
 * dilerilor); aici se alege doar ce se vede in documente, ordinea si prescurtarea. Jos: ce tip de curs primeste
 * un document nou, dupa felul lui si dupa contract.
 */
export function RateTypes({ canEdit }) {
  const [data, setData] = useState(null);
  const [types, setTypes] = useState([]);
  const [rules, setRules] = useState([]);
  const [dirty, setDirty] = useState(false);
  // Bancile nefolosite stau stranse: lista de pe curs.md e lunga, iar firma lucreaza cu doua-trei.
  const [showAll, setShowAll] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const load = (fresh) => { setData(fresh); setTypes(fresh.types); setRules(fresh.rules); setDirty(false); };
  useEffect(() => { request("/api/rate-types/").then(load).catch((e) => setError(e.message)); }, []);
  if (!data) return error ? <p className="error" role="alert">{error}</p> : <p className="muted">Se încarcă tipurile de curs…</p>;

  const touch = () => { setDirty(true); setNotice(""); };
  const setType = (index, patch) => { setTypes(types.map((row, i) => (i === index ? { ...row, ...patch } : row))); touch(); };
  const setRule = (index, patch) => { setRules(rules.map((row, i) => (i === index ? { ...row, ...patch } : row))); touch(); };
  const shown = types.filter((row) => row.visible);
  const wasHidden = new Set(data.types.filter((row) => !row.visible).map((row) => row.key));
  const folded = types.filter((row) => !row.visible && wasHidden.has(row.key)).length;
  const general = (rule) => !rule.doc_type && !rule.contract;
  const save = async () => {
    setError("");
    try {
      load(await request("/api/rate-types/", { method: "PUT", body: { types: types.map(({ key, visible, short }) => ({ key, visible, short })), rules } }));
      setNotice("Salvat. Documentele noi iau cursul după aceste reguli; cele existente își păstrează tipul.");
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <div className="rate-types">
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      <div className="card">
        <h3>Tipuri de curs</h3>
        <p className="muted">
          Lista se completează singură: cursul oficial, băncile de pe curs.md și fiecare diler, al cărui curs se calculează pe fiecare zi din bilanțul lui.
          Bifează tipurile pe care vrei să le vezi când alegi cursul pe un document.
        </p>
        <div className="scroll">
          <table className="rates-table rate-types-table">
            <thead>
              <tr><th>În documente</th><th>Tip de curs</th><th>Prescurtare</th><th>De unde vine</th><th className="num">USD azi</th><th className="num">EUR azi</th>{canEdit && <th>Ordine</th>}</tr>
            </thead>
            <tbody>
              {types.map((row, index) => (showAll || row.visible || !wasHidden.has(row.key)) && (
                <tr key={row.key} className={row.visible ? "" : "hidden-type"}>
                  <td>
                    <input
                      type="checkbox" aria-label={`${row.name}: se vede în documente`} checked={row.visible}
                      disabled={!canEdit || row.key === "bnm"} title={row.key === "bnm" ? "Cursul oficial se vede mereu" : undefined}
                      onChange={(e) => setType(index, { visible: e.target.checked })}
                    />
                  </td>
                  <td className="strong">{row.name}</td>
                  <td><input aria-label={`${row.name}: prescurtare`} className="short" maxLength={8} value={row.short} disabled={!canEdit} onChange={(e) => setType(index, { short: e.target.value })} /></td>
                  <td className="muted">{ORIGIN[row.kind]}</td>
                  <td className="num">{rateText(row.today?.USD, 4)}</td>
                  <td className="num">{rateText(row.today?.EUR, 4)}</td>
                  {canEdit && (
                    <td className="order">
                      <button type="button" className="link" aria-label={`${row.name}: mai sus`} disabled={index === 0} onClick={() => { setTypes(moveRow(types, index, -1)); touch(); }}>↑</button>
                      <button type="button" className="link" aria-label={`${row.name}: mai jos`} disabled={index === types.length - 1} onClick={() => { setTypes(moveRow(types, index, 1)); touch(); }}>↓</button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {(folded > 0 || showAll) && (
          <button type="button" className="link" onClick={() => setShowAll(!showAll)}>
            {showAll ? "Ascunde băncile nefolosite" : `Arată și celelalte ${folded} cursuri de pe curs.md`}
          </button>
        )}
      </div>

      <div className="card">
        <h3>Curs implicit pe documente</h3>
        <p className="muted">
          Ce tip de curs primește un document nou în valută. Regula cea mai precisă câștigă; cursul se poate schimba oricând pe document.
          Documentele unui diler iau singure cursul lui.
        </p>
        <div className="rule-rows">
          {rules.map((rule, index) => (
            <div key={index} className="rule-row">
              {general(rule) ? <strong className="rule-all">Toate documentele</strong> : (
                <>
                  <select aria-label="Felul documentului" value={rule.doc_type} disabled={!canEdit} onChange={(e) => setRule(index, { doc_type: e.target.value })}>
                    <option value="">toate documentele</option>
                    {data.docs.map((doc) => <option key={doc.code} value={doc.code}>{doc.title}</option>)}
                  </select>
                  <select aria-label="Felul contractului" value={rule.contract} disabled={!canEdit} onChange={(e) => setRule(index, { contract: e.target.value })}>
                    {CONTRACTS.map(([code, title]) => <option key={code} value={code}>{title}</option>)}
                  </select>
                </>
              )}
              <span className="muted" aria-hidden="true">→</span>
              <select aria-label="Tip de curs" value={rule.rate_type} disabled={!canEdit} onChange={(e) => setRule(index, { rate_type: e.target.value })}>
                {!shown.some((row) => row.key === rule.rate_type) && <option value={rule.rate_type}>{types.find((row) => row.key === rule.rate_type)?.name ?? "tip ascuns"}</option>}
                {shown.map((row) => <option key={row.key} value={row.key}>{row.name}</option>)}
              </select>
              {canEdit && !general(rule) && <button type="button" className="link danger" onClick={() => { setRules(rules.filter((_, i) => i !== index)); touch(); }}>Scoate</button>}
            </div>
          ))}
        </div>
        {canEdit && (
          <button type="button" onClick={() => { setRules([...rules, { doc_type: data.docs[0].code, contract: "", rate_type: shown[0]?.key ?? "bnm" }]); touch(); }}>
            Adaugă o excepție
          </button>
        )}
      </div>

      {canEdit
        ? <div className="tools"><button type="button" className="primary" disabled={!dirty} onClick={save}>Salvează</button>{dirty && <button type="button" onClick={() => load(data)}>Renunță</button>}</div>
        : <p className="muted">Tipurile de curs și cursul implicit le schimbă administratorul.</p>}
    </div>
  );
}
