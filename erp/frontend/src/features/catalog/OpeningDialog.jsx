import React, { useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";
import { realWarehouses } from "../setup/Warehouses.jsx";

/* Soldul initial din 1C: o inventariere in ciorna, cu cantitatea si costul din contul 217.
   Ciorna nu misca stocul; se verifica, se scaneaza seriile si abia apoi se inregistreaza. */
export function OpeningDialog({ onClose }) {
  const refs = useRefs();
  const [warehouse, setWarehouse] = useState(realWarehouses(refs.warehouses)[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(null);

  const create = async () => {
    setBusy(true);
    setError("");
    try {
      setDone(await request("/api/sync1c/opening/", { method: "POST", body: { warehouse } }));
      refs.bump?.();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const open = () => {
    onClose();
    refs.openDocument("inventory", done.id);
  };

  return (
    <Dialog
      title="Soldul inițial din 1C"
      onClose={onClose}
      footer={done ? (
        <>
          <button type="button" className="primary" onClick={open}>Deschide inventarierea</button>
          <button type="button" onClick={onClose}>Închide</button>
        </>
      ) : (
        <>
          <button type="button" className="primary" onClick={create} disabled={busy || !warehouse}>{busy ? "Se creează…" : "Creează ciorna"}</button>
          <button type="button" onClick={onClose}>Anulează</button>
        </>
      )}
    >
      {done ? (
        <>
          <p>Am creat o inventariere în ciornă cu {done.lines} {done.lines === 1 ? "produs" : "produse"}.</p>
          {done.missing.length > 0 && (
            <p className="muted">
              {done.missing.length} {done.missing.length === 1 ? "cod din 1C nu există" : "coduri din 1C nu există"} în DM și au rămas pe dinafară: {done.missing.slice(0, 8).join(", ")}{done.missing.length > 8 ? "…" : ""}
            </p>
          )}
          <p className="muted">Verific-o, scanează seriile la produsele cu serii și abia apoi înregistreaz-o.</p>
        </>
      ) : (
        <>
          <p>Creez o inventariere în ciornă cu cantitatea și costul fiecărui produs din contabilitatea 1C (contul 217), citite la ultima sincronizare.</p>
          <p className="muted">Ciorna nu schimbă stocul. După ce scanezi seriile și o înregistrezi, stocul din DM va fi egal cu cel din 1C.</p>
          <label>Depozitul
            <select value={warehouse} onChange={(e) => setWarehouse(Number(e.target.value))}>
              {realWarehouses(refs.warehouses).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
          </label>
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </Dialog>
  );
}
