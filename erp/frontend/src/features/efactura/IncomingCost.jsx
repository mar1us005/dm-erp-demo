import React, { useEffect, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { ItemDialog } from "../catalog/ItemDialog.jsx";
import { COST_KINDS } from "../documents/receiptCosts.js";
import { dayOrDash as day } from "../../lib/dateText.js";


/**
 * Factura unui transportator sau declarant vamal devine cheltuiala pe intrarea marfii: suma fara TVA intra in
 * cheltuielile intrarii, pe agentul cu codul fiscal din factura. Se leaga doar de o intrare in ciorna; cea inregistrata
 * se anuleaza intai, ca sa se refaca loturile cu costul nou.
 */
export function IncomingCost({ invoice, onClose, onDone }) {
  const refs = useRefs();
  const [data, setData] = useState(null);
  const [kind, setKind] = useState("transport");
  const [chosen, setChosen] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [agent, setAgent] = useState(false);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true;
    request(`/api/efactura/incoming/${invoice.id}/cost-targets/`)
      .then((answer) => {
        if (!live) return;
        setData(answer);
        setKind(answer.kind);
        setChosen(answer.linked ?? answer.receipts.find((row) => row.editable)?.id ?? null);
      })
      .catch((e) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [invoice.id, version]);

  const run = async (path, body) => {
    setBusy(true);
    setError("");
    try {
      await request(`/api/efactura/incoming/${invoice.id}/${path}/`, { method: "POST", body });
      refs.bump();
      onDone?.();
      onClose();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };
  const linked = data?.linked ?? null;
  const target = data?.receipts.find((row) => row.id === chosen);
  const blocker = !data ? "Se citesc intrările…" : linked ? "" : !data.partner ? "Firma din factură nu este în agenți." : !target ? "Alege intrarea." : !target.editable ? "Intrarea aleasă este înregistrată." : "";

  return (
    <>
    <Dialog
      title={`Cheltuială pe o intrare: ${invoice.seria} ${invoice.number}`} subtitle={`${invoice.supplier_name || invoice.supplier_idno} · ${day(invoice.issued_on)}`}
      onClose={onClose} size="incoming"
      footer={(
        <>
          <span className="spacer" />
          {blocker && data && <span className="muted incoming-blocker">{blocker}</span>}
          <button type="button" onClick={onClose}>Închide</button>
          {linked
            ? <>
                <button type="button" onClick={() => { refs.openDocument("receipt", linked); onClose(); }}>Deschide intrarea</button>
                <button type="button" className="danger" disabled={busy} onClick={() => run("uncost")}>Dezleagă</button>
              </>
            : <button type="button" className="primary" disabled={Boolean(blocker) || busy} onClick={() => run("cost", { receipt: chosen, kind })}>{busy ? "Se leagă…" : "Leagă de intrare"}</button>}
        </>
      )}
    >
      {error && <p className="error" role="alert">{error}</p>}
      <dl className="incoming-facts">
        <div><dt>Suma fără TVA</dt><dd>{data ? `${money(data.amount)} lei` : "…"} <span className="muted">din {money(invoice.total)} cu TVA</span></dd></div>
        <div><dt>Felul</dt><dd>
          <select aria-label="Felul cheltuielii" value={kind} disabled={Boolean(linked)} onChange={(e) => setKind(e.target.value)}>
            {COST_KINDS.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
          </select>
        </dd></div>
        <div><dt>Datorie către</dt><dd>{invoice.supplier_name || "—"} <span className="muted">{invoice.supplier_idno}</span></dd></div>
      </dl>
      {data && !data.partner && !linked && (
        <p className="client-warning warn incoming-supplier" role="status">
          Firma cu codul fiscal {invoice.supplier_idno} nu este în agenți. Cheltuiala devine datorie către ea, deci trebuie creată întâi.
          <button type="button" onClick={() => setAgent(true)}>Creează agentul</button>
        </p>
      )}
      {linked
        ? <p className="notice" role="status">Factura este cheltuială pe intrarea {data.receipts.find((row) => row.id === linked)?.number ?? linked}. Ca s-o muți pe altă intrare, dezleag-o întâi.</p>
        : <p className="muted">Suma intră în cheltuielile intrării alese și, la înregistrare, în costul mărfii. Se leagă doar de o intrare în ciornă; pe cea înregistrată anulează întâi înregistrarea.</p>}
      {data && !linked && (
        <div className="scroll fill">
          <table className="cost-targets">
            <thead><tr><th aria-label="Aleasă" /><th>Intrarea</th><th>Data</th><th>Furnizor</th><th className="num">Total</th><th>Stare</th><th className="num">Cheltuieli</th></tr></thead>
            <tbody>
              {data.receipts.length === 0 && <tr><td colSpan={7} className="muted">Nicio intrare în jurul datei facturii.</td></tr>}
              {data.receipts.map((row) => (
                <tr key={row.id} className={row.editable ? "" : "muted"} onClick={() => row.editable && setChosen(row.id)} onDoubleClick={() => refs.openDocument("receipt", row.id)}>
                  <td><input type="radio" name="cost-receipt" aria-label={`Intrarea ${row.number}`} checked={chosen === row.id} disabled={!row.editable} onChange={() => setChosen(row.id)} /></td>
                  <td>{row.number || <span className="muted">ciornă fără număr</span>}</td><td>{day(row.date)}</td><td>{row.partner}</td><td className="num">{money(row.total)}</td>
                  <td>{row.editable ? "ciornă" : "înregistrată"}</td><td className="num">{row.costs || ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Dialog>
    {agent && (
      <ItemDialog
        kind="partners" initial={{ name: invoice.supplier_name, fiscal_code: invoice.supplier_idno }}
        note={`În factură: ${invoice.supplier_name || invoice.supplier_idno}`}
        onClose={() => setAgent(false)} onSaved={() => { refs.bump(); setAgent(false); setVersion((v) => v + 1); }}
      />
    )}
    </>
  );
}
