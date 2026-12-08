import React, { useState } from "react";
import { confirmAction } from "../../components/Confirm.jsx";
import { Dialog } from "../../components/Dialog.jsx";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { isAdmin } from "../../layout/menus.js";
import { useRefs } from "../../state/refs.js";

export const WAREHOUSE_KINDS = [["real", "Real (DM)"], ["onec", "Virtual 1C"]];
const BLANK = { name: "", kind: "real", responsible: "", address: "", is_default: false };
const qty = (value) => Number(value ?? 0).toLocaleString("ro-MD", { maximumFractionDigits: 3 });

/** Depozitele reale, in care se fac documentele (din lista de alegere din documente). */
export const realWarehouses = (warehouses) => warehouses.filter((w) => w.kind !== "onec");

/** Depozitele: cele reale tin marfa si documentele din DM; cel virtual 1C arata doar ce are contabilitatea 1C. */
export function Warehouses() {
  const refs = useRefs();
  const editable = isAdmin(refs.me);
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState("");
  const attempt = async (work) => {
    try {
      setError("");
      await work();
      refs.bump();
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    }
  };
  const save = async (event) => {
    event.preventDefault();
    const { id, name, kind, responsible, address, is_default: isDefault } = editing;
    const body = { name, kind, responsible, address, is_default: isDefault };
    const before = refs.warehouses.find((w) => w.id === id);
    if (before && before.name !== body.name.trim() && !(await confirmAction({
      title: "Redenumești depozitul?", message: `„${before.name}” devine „${body.name.trim()}” peste tot, și în documentele vechi.`, confirm: "Salvează",
    }))) return;
    const ok = await attempt(() => request(id ? `/api/warehouses/${id}/` : "/api/warehouses/", {
      method: id ? "PATCH" : "POST", body: { ...body, name: body.name.trim(), company: before?.company ?? refs.companies[0]?.id },
    }));
    if (ok) setEditing(null);
  };
  const remove = async (warehouse) => {
    if (!(await confirmAction({
      title: `Ștergi depozitul ${warehouse.name}?`, message: "Merge doar dacă depozitul n-a fost folosit în niciun document.", confirm: "Șterge", danger: true,
    }))) return;
    attempt(() => request(`/api/warehouses/${warehouse.id}/`, { method: "DELETE" }));
  };
  const set = (field) => (e) => setEditing({ ...editing, [field]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  return (
    <section className="content full scrolling setup-page">
      <header className="card-head">
        <h2>Depozite</h2>
        {editable && <button type="button" className="primary" onClick={() => { setError(""); setEditing({ ...BLANK }); }}>Depozit nou</button>}
      </header>
      <p className="muted">
        În depozitele <b>reale</b> se fac intrările, facturile și transferurile. Depozitul <b>virtual 1C</b> arată doar ce are contabilitatea 1C
        la ultima sincronizare; nu se alege în documente, deci nu există evidență dublă.
      </p>
      {error && !editing && <p className="error" role="alert">{error}</p>}
      <div className="scroll">
        <table>
          <thead><tr><th>Denumire</th><th>Tip</th><th>Responsabil</th><th>Adresă</th><th>În documente</th>{editable && <th />}</tr></thead>
          <tbody>
            {refs.warehouses.map((w) => (
              <tr key={w.id} onDoubleClick={() => editable && setEditing({ ...BLANK, ...w })}>
                <td><strong>{w.name}</strong></td>
                <td>
                  {w.kind === "onec" ? <span className="tag sync">virtual 1C</span> : <span className="tag ok">real</span>}
                  {w.onec && <span className="muted"> · {w.onec.positions} poziții, {qty(w.onec.qty)} buc, {money(w.onec.value)} lei</span>}
                </td>
                <td>{w.responsible || "—"}</td>
                <td>{w.address || "—"}</td>
                <td>{w.kind === "onec" ? <span className="muted">nu</span> : w.is_default ? "implicit" : "da"}</td>
                {editable && (
                  <td className="num">
                    {w.kind !== "onec" && !w.is_default && <><button type="button" className="link" onClick={() => attempt(() => request(`/api/warehouses/${w.id}/`, { method: "PATCH", body: { is_default: true } }))}>Fă-l implicit</button>{" "}</>}
                    <button type="button" className="link" onClick={() => { setError(""); setEditing({ ...BLANK, ...w }); }}>Modifică</button>{" "}
                    <button type="button" className="link" onClick={() => remove(w)}>Șterge</button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && (
        <Dialog
          title={editing.id ? `Depozit: ${editing.name}` : "Depozit nou"}
          size="small"
          onClose={() => setEditing(null)}
          footer={<><button type="button" onClick={() => setEditing(null)}>Anulează</button><button className="primary" form="warehouse-form" disabled={!editing.name.trim()}>Salvează</button></>}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <form id="warehouse-form" className="grid" onSubmit={save}>
            <label className="wide">Denumire<input data-autofocus value={editing.name} maxLength={100} onChange={set("name")} required /></label>
            <label className="wide">Tip
              <select value={editing.kind} onChange={(e) => setEditing({ ...editing, kind: e.target.value, is_default: e.target.value === "onec" ? false : editing.is_default })}>
                {WAREHOUSE_KINDS.map(([key, title]) => <option key={key} value={key}>{title}</option>)}
              </select>
            </label>
            <label className="wide">Responsabil<input value={editing.responsible} maxLength={100} onChange={set("responsible")} /></label>
            <label className="wide">Adresă<input value={editing.address} maxLength={250} onChange={set("address")} /></label>
            {editing.kind === "real" && <label className="check wide"><input type="checkbox" checked={editing.is_default} onChange={set("is_default")} />Propus în documentele noi</label>}
          </form>
        </Dialog>
      )}
    </section>
  );
}
