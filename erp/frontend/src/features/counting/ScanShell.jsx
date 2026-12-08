import React, { useState } from "react";
import { ConfirmHost } from "../../components/Confirm.jsx";
import { ErrorBoundary } from "../../components/ErrorBoundary.jsx";
import { ScanQueue } from "../warehouse/ScanQueue.jsx";
import { CountApp } from "./CountApp.jsx";

/**
 * Aplicatia depozitarului, pe tot ecranul scanerului: fara meniuri si fara ferestre. Doua lucruri de facut:
 * inventarierea si documentele trimise la depozit pentru scanare.
 */
export function ScanShell({ me, onLogout, onExit }) {
  const [tab, setTab] = useState("count");
  return (
    <div className="scan-shell">
      <nav className="scan-nav" aria-label="Lucrul depozitarului">
        <button type="button" className={tab === "count" ? "active" : ""} onClick={() => setTab("count")}>Inventariere</button>
        <button type="button" className={tab === "docs" ? "active" : ""} onClick={() => setTab("docs")}>Documente</button>
        <span className="spacer" />
        {onExit && <button type="button" onClick={onExit} title="Înapoi la aplicația întreagă">DM</button>}
        <button type="button" onClick={onLogout} title={`Ieșire (${me.name || me.username})`}>Ieșire</button>
      </nav>
      <main>
        <ErrorBoundary where="Scaner" title="Ecranul nu s-a putut afișa">
          {tab === "count" ? <CountApp me={me} /> : <ScanQueue />}
        </ErrorBoundary>
      </main>
      <ConfirmHost />
    </div>
  );
}
