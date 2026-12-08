import React, { useState } from "react";
import { LogOut, Monitor, Pencil } from "lucide-react";
import { useList } from "../../hooks/useList.js";
import { downloadFile, request } from "../../lib/api.js";
import { deviceName, when } from "../../lib/device.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { useRefs } from "../../state/refs.js";
import { Dialog } from "../../components/Dialog.jsx";

/* Dispozitivele conectate: ale mele (mine) sau ale tuturor (administrator). */
export function DeviceList({ mine = false }) {
  const refs = useRefs();
  const url = mine ? "/api/me/sessions/" : "/api/sessions/";
  const { rows, error, setError, reload } = useList(url);
  const [notice, setNotice] = useState("");
  const [naming, setNaming] = useState(null);
  const rename = async (event) => {
    event.preventDefault();
    const { row, value } = naming;
    setNaming(null);
    setNotice("");
    try {
      await request(`${url}${row.id}/`, { method: "PATCH", body: { device_name: value } });
      setNotice(value.trim() ? `Dispozitivul se numește de acum „${value.trim()}”.` : "Denumirea a fost ștearsă.");
      reload();
    } catch (e) {
      setError(e.message);
    }
  };
  const close = async (row) => {
    if (!(await confirmAction({
      title: "Deconectezi dispozitivul?", message: `${deviceName(row.user_agent)}${row.user ? ` (${row.name || row.user})` : ""} va trebui să se autentifice din nou.`, confirm: "Deconectează",
    }))) return;
    setNotice("");
    try {
      await request(`${url}${row.id}/`, { method: "DELETE" });
      setNotice(`${deviceName(row.user_agent)} a fost deconectat.`);
      reload();
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      <div className="scroll">
        <table>
          <thead><tr><th></th>{!mine && <th>Utilizator</th>}<th>Dispozitiv</th><th>Adresă IP</th><th>Ultima activitate</th><th>Conectat din</th><th></th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} onDoubleClick={mine ? undefined : () => setNaming({ row, value: row.device_name || "" })}>
                <td className="icon"><Monitor size={16} aria-hidden="true" /></td>
                {!mine && <td>{row.name || row.user} <span className="muted">{row.name ? row.user : ""}</span></td>}
                <td>
                  {row.device_name ? <><b>{row.device_name}</b> <span className="muted">{deviceName(row.user_agent)}</span></> : deviceName(row.user_agent)}
                  {row.current && <span className="pill-state good">acesta</span>}
                </td>
                <td>{row.ip || "—"}</td>
                <td>{when(row.last_seen)}</td>
                <td>{when(row.created_at)}</td>
                <td className="actions-cell">
                  {!mine && <button className="ghost" onClick={() => setNaming({ row, value: row.device_name || "" })}><Pencil size={14} aria-hidden="true" /> Denumire</button>}
                  {!mine && <button className="ghost" onClick={() => refs.actions.admin("journal", { user: row.user })}>Jurnal</button>}
                  {!row.current && <button className="ghost" onClick={() => close(row)}><LogOut size={14} aria-hidden="true" /> Deconectează</button>}
                </td>
              </tr>
            ))}
            {!rows.length && <tr><td colSpan="7" className="muted">Niciun dispozitiv conectat.</td></tr>}
          </tbody>
        </table>
      </div>
      {naming && (
        <Dialog
          title="Denumirea dispozitivului"
          subtitle={`${deviceName(naming.row.user_agent)}, ${naming.row.name || naming.row.user}. Denumirea rămâne a aparatului și apare în jurnale.`}
          size="small"
          dirty={naming.value !== (naming.row.device_name || "")}
          onClose={() => setNaming(null)}
          footer={<><button type="button" onClick={() => setNaming(null)}>Anulează</button><button className="primary" form="device-form">Salvează</button></>}
        >
          <form id="device-form" onSubmit={rename}>
            <label>Denumire, de exemplu „Casa 1”
              <input data-autofocus maxLength={60} value={naming.value} onChange={(e) => setNaming({ ...naming, value: e.target.value })} />
            </label>
          </form>
        </Dialog>
      )}
    </>
  );
}

export function Devices() {
  const [error, setError] = useState("");
  const certificate = () => {
    setError("");
    downloadFile("/api/certificate/", "DM-certificat.crt").catch((e) => setError(e.message));
  };
  return (
    <section className="content">
      <header className="card-head">
        <h2>Dispozitive conectate</h2>
        <button type="button" onClick={certificate} title="Se instalează o dată pe telefon sau scaner, înainte de prima deschidere prin HTTPS">Certificat pentru telefon</button>
      </header>
      {error && <p className="error" role="alert">{error}</p>}
      <DeviceList />
    </section>
  );
}
