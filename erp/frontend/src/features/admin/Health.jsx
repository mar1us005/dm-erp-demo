import React, { useEffect, useState } from "react";
import { request } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";

const STATES = { ok: ["good", "În regulă"], warn: ["warn", "De văzut"], bad: ["bad", "Nu merge"], off: ["", "Nefolosit"] };

/** Unde se repara ce arata randul: sectiunea din Administrare si, la nevoie, filtrul ei. */
export function fixPlace(code) {
  if (code.startsWith("disk:")) return ["server"];
  return { maib: ["maib"], efactura: ["efactura"], onec: ["onec"], backup: ["server"], update: ["server"], certificate: ["devices"], https: ["server"], logins: ["journal", { kind: "login" }] }[code] ?? null;
}

/** Ordinea pe ecran: ce nu merge, ce e de vazut, ce e in regula, ce nu se foloseste. */
const SEVERITY = { bad: 0, warn: 1, ok: 2, off: 3 };
export const bySeverity = (checks) => [...(checks ?? [])].sort((a, b) => (SEVERITY[a.state] ?? 9) - (SEVERITY[b.state] ?? 9));

/* Cate avertizari are administratorul: randurile „de vazut” si „nu merge”. */
export const alertCount = (checks) => (checks ?? []).filter((row) => row.state === "warn" || row.state === "bad").length;

/* Verificarile sistemului (agentul 1C, legaturile, discurile, certificatele, actualizarea), cu „Verifică acum” si
   „Deschide” spre sectiunea din Administrare unde se repara. Sta in pagina „Stare și sarcini”: o singura pagina de stare. */
export function SystemChecks({ checks, onChanged }) {
  const refs = useRefs();
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { if (checks) window.dispatchEvent(new Event("dm-alerts")); }, [checks]);
  if (!checks) return null;
  const run = async (code) => {
    setBusy(code);
    setNotice(null);
    try {
      const answer = await request("/api/system/health/", { method: "POST", body: { code, company: refs.companies[0]?.id } });
      setNotice(answer.result);
      setError("");
      onChanged?.();
    } catch (e) {
      setError(e.message);
    }
    setBusy("");
  };
  const alerts = alertCount(checks);
  return (
    <section className="system-checks">
      <h3>Sistemul</h3>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className={notice.ok ? "notice" : "error"} role="status">{notice.message}</p>}
      <p className={alerts ? "error" : "notice"}>{alerts ? `${alerts} ${alerts === 1 ? "lucru cere" : "lucruri cer"} atenție.` : "Totul merge."}</p>
      <div className="scroll">
        <table>
          <thead><tr><th>Ce</th><th>Stare</th><th>Detalii</th><th></th></tr></thead>
          <tbody>
            {bySeverity(checks).map((row) => (
              <tr key={row.code} onDoubleClick={fixPlace(row.code) ? () => refs.actions.admin(...fixPlace(row.code)) : undefined}>
                <td>{row.title}</td>
                <td><span className={`pill-state ${STATES[row.state][0]}`}>{STATES[row.state][1]}</span></td>
                <td className="wrap">{row.text}</td>
                <td className="actions-cell">
                  {row.action && <button className="ghost" disabled={Boolean(busy)} onClick={() => run(row.action)}>{busy === row.action ? "Se verifică…" : "Verifică acum"}</button>}
                  {fixPlace(row.code) && <button className="ghost" onClick={() => refs.actions.admin(...fixPlace(row.code))}>Deschide</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
