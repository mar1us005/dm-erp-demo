import React, { useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { kindFromCode } from "../catalog/PartnerFields.jsx";
import { sameCode } from "./clients.js";

/**
 * Primul pas la un agent nou: codul fiscal. DM cauta agentul la SFS si deschide fisa gata completata.
 * Daca codul il are deja alt agent, se deschide acela. Fara cod fiscal (persoane fizice) fisa se deschide goala.
 */
export function NewAgent({ others, onClose, onStart, onOpenExisting }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const clean = code.trim();
  const twin = sameCode(others, clean);
  const start = (values = {}) => onStart({ fiscal_code: clean, kind: kindFromCode(clean), ...values });
  const search = async (event) => {
    event.preventDefault();
    if (!clean || twin) return;
    try {
      setBusy(true);
      setProblem("");
      const info = await request(`/api/efactura/taxpayer/?code=${encodeURIComponent(clean)}`);
      start({ name: info.name || "", address: info.address || "", vat_code: info.vat_code || "" });
    } catch (e) {
      setProblem(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      title="Agent nou"
      subtitle="Scrie codul fiscal și restul datelor vin de la SFS."
      size="small"
      onClose={onClose}
      footer={(
        <>
          <button type="button" className="link" onClick={() => onStart({})}>Fără cod fiscal</button>
          <span className="spacer" />
          <button type="button" onClick={onClose}>Anulează</button>
        </>
      )}
    >
      <form className="new-agent" onSubmit={search}>
        <div className="code-row">
          <label>Cod fiscal (IDNO sau IDNP)
            <input data-autofocus inputMode="numeric" value={code} maxLength={20} onChange={(e) => { setCode(e.target.value); setProblem(""); }} />
          </label>
          {clean && !twin && <button className="primary">{busy ? "Se caută…" : "Caută"}</button>}
        </div>
        {twin && (
          <p className="notice" role="status">
            Codul fiscal îl are deja „{twin.name}”.{" "}
            <button type="button" className="link" onClick={() => onOpenExisting(twin)}>Deschide-l pe acela</button>
          </p>
        )}
        {problem && (
          <p className="error" role="alert">
            {problem}{" "}
            <button type="button" className="link" onClick={() => start()}>Continuă fără datele SFS</button>
          </p>
        )}
      </form>
    </Dialog>
  );
}
