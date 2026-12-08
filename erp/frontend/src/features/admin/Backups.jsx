import React, { useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";

const size = (bytes) => `${(Number(bytes || 0) / 1024 / 1024).toLocaleString("ro-MD", { maximumFractionDigits: 1 })} MB`;

export function Backups() {
  const company = useRefs().companies[0]?.id;
  const { rows: status, error, reload } = useList("/api/backup-status/");
  const [started, setStarted] = useState(null);
  const [busy, setBusy] = useState(false);
  const healthy = status.ok && !status.stale;
  const run = async () => {
    setBusy(true);
    try {
      setStarted((await request("/api/system/health/", { method: "POST", body: { code: "backup", company } })).result);
      reload();
    } catch (e) {
      setStarted({ ok: false, message: e.message });
    }
    setBusy(false);
  };
  return (
    <section className="content">
      <header className="card-head">
        <h2>Copii de siguranță</h2>
        <button type="button" disabled={busy} onClick={run}>{busy ? "Se pornește…" : "Fă o copie acum"}</button>
      </header>
      {started && <p className={started.ok ? "notice" : "error"} role="status">{started.message}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {status.time !== undefined && (healthy
        ? <p className="notice" role="status">Ultima copie este în regulă.</p>
        : <p className="error" role="alert">{status.stale && status.ok ? "Ultima copie este mai veche de două zile." : status.message}</p>)}
      {status.time && (
        <div className="card">
          <dl>
            <dt>Data</dt><dd>{new Date(status.time).toLocaleString("ro-MD")}</dd>
            <dt>Fișier</dt><dd>{status.file}</dd>
            <dt>Mărime</dt><dd>{size(status.size)}</dd>
            <dt>Restaurare de probă</dt><dd>{status.restored ? "Reușită" : "Nu"}</dd>
            <dt>Al doilea loc</dt><dd>{status.copy || "Lipsește"}</dd>
          </dl>
        </div>
      )}
    </section>
  );
}
