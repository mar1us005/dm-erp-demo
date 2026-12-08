import { DateInput } from "../../components/DateInput.jsx";
import React, { useEffect, useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { useRefs } from "../../state/refs.js";
import { shownDate as shown } from "../../lib/dateText.js";

const FIELDS = [
  ["min_password", "Lungimea minimă a parolei", "caractere"],
  ["lock_after", "Blocare după parole greșite", "încercări"],
  ["lock_minutes", "Durata blocării", "minute"],
  ["idle_hours", "Sesiune închisă după lipsă de activitate", "ore"],
  ["max_days", "Durata maximă a unei sesiuni", "zile"],
  ["lock_idle_minutes", "Blocarea ecranului după lipsă de activitate (0 = niciodată)", "minute"],
];

/* Regulile de securitate pe care le alege administratorul. Se aplica de la urmatoarea intrare sau cerere. */
export function SecurityRules() {
  const { rows: settings, error, setError, reload } = useList("/api/security-settings/");
  const [form, setForm] = useState(null);
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (settings.limits) setForm(Object.fromEntries(FIELDS.map(([name]) => [name, String(settings[name])])));
  }, [settings]);
  const toggle = async (value) => {
    if (!(await confirmAction(value
      ? { title: "Ceri verificarea în doi pași?", message: "Administratorii fără telefon configurat vor trebui să-l configureze la următoarea intrare.", confirm: "Cere" }
      : { title: "Renunți la verificarea în doi pași?", message: "Administratorii vor intra doar cu parola. Contul devine mai ușor de spart.", confirm: "Renunță", danger: true }))) return;
    try {
      await request("/api/security-settings/", { method: "PATCH", body: { require_2fa_admins: value } });
      reload();
    } catch (e) {
      setError(e.message);
    }
  };
  const save = async (event) => {
    event.preventDefault();
    setNotice("");
    try {
      await request("/api/security-settings/", { method: "PATCH", body: form });
      setError("");
      setNotice("Regulile au fost salvate.");
      reload();
    } catch (e) {
      setError(e.message);
    }
  };
  if (!form) return <section className="content">{error && <p className="error" role="alert">{error}</p>}</section>;
  const changed = FIELDS.some(([name]) => form[name] !== String(settings[name]));
  return (
    <section className="content scrolling">
      <h2>Reguli de securitate</h2>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      <form onSubmit={save} className="card grid rules">
        {FIELDS.map(([name, title, unit]) => (
          <label key={name}>{title}, {unit}
            <input type="number" min={settings.limits[name][0]} max={settings.limits[name][1]} required value={form[name]} onChange={(e) => setForm({ ...form, [name]: e.target.value })} />
            <span className="muted small">între {settings.limits[name][0]} și {settings.limits[name][1]}</span>
          </label>
        ))}
        <button className="primary" disabled={!changed}>Salvează regulile</button>
      </form>
      <label className="check"><input type="checkbox" checked={settings.require_2fa_admins} onChange={(e) => toggle(e.target.checked)} /> Verificarea în doi pași este obligatorie pentru administratori</label>
    </section>
  );
}


/* Perioada inchisa: pana la data aleasa documentele nu se mai inregistreaza si nu se mai anuleaza. */
export function ClosedPeriod() {
  const company = useRefs().companies[0]?.id;
  const url = company ? `/api/system/period/?company=${company}` : "";
  const { rows: data, error, setError, reload } = useList(url);
  const [day, setDay] = useState("");
  const [notice, setNotice] = useState("");
  const current = data.locked_until ?? "";
  useEffect(() => { setDay(current); }, [current]);
  const save = async (value) => {
    const ask = value
      ? { title: `Închizi perioada până la ${shown(value)}?`, message: "Documentele cu data până în această zi, inclusiv, nu se mai pot înregistra și nici anula.", confirm: "Închide perioada" }
      : { title: "Redeschizi perioada?", message: "Documentele vechi se vor putea din nou înregistra și anula.", confirm: "Redeschide", danger: true };
    if (!(await confirmAction(ask))) return;
    setNotice("");
    try {
      await request(url, { method: "PATCH", body: { locked_until: value } });
      setError("");
      setNotice(value ? `Perioada este închisă până la ${shown(value)}.` : "Perioada este deschisă.");
      reload();
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <section className="content">
      <h2>Perioadă închisă</h2>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {data.locked_until !== undefined && (
        <>
          <p>{current ? <>Închisă până la <b>{shown(current)}</b>, inclusiv.</> : "Nicio perioadă nu este închisă."}</p>
          <form className="row-form period" onSubmit={(event) => { event.preventDefault(); save(day); }}>
            <label>Închide până la data de
              <DateInput required max={new Date().toISOString().slice(0, 10)} value={day} onChange={(e) => setDay(e.target.value)} />
            </label>
            <button className="primary" disabled={!day || day === current}>Închide perioada</button>
            {current && <button type="button" onClick={() => save("")}>Redeschide tot</button>}
          </form>
        </>
      )}
    </section>
  );
}

/* Ce poate face fiecare rol. Operatorul si depozitarul se schimba cu o bifa; administratorul ramane cum e. */
export function Rights() {
  const { rows: loaded, error, setError } = useList("/api/roles/rights/");
  const [saved, setSaved] = useState(null);
  const data = saved ?? loaded;
  const roles = data.roles ?? [];
  const toggle = async (role, row, on) => {
    try {
      setSaved(await request("/api/roles/rights/", { method: "PATCH", body: { role: role.code, kind: row.kind, key: row.key, on } }));
      setError("");
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <section className="content">
      <h2>Drepturi pe roluri</h2>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="scroll fill">
        <table className="rights">
          <thead><tr><th>Ce</th>{roles.map((role) => <th key={role.code}>{role.title}</th>)}</tr></thead>
          {(data.groups ?? []).map((group) => (
            <tbody key={group.title}>
              <tr className="group-row"><th colSpan={roles.length + 1} scope="colgroup">{group.title}</th></tr>
              {group.rows.map((row) => (
                <tr key={row.title}>
                  <td>{row.title}</td>
                  {roles.map((role) => {
                    const value = row.values[role.code];
                    if (role.editable && row.kind !== "rule") {
                      return (
                        <td key={role.code}>
                          <label className="check"><input type="checkbox" aria-label={`${role.title}: ${row.title}`} checked={value === "lucrează"} onChange={(e) => toggle(role, row, e.target.checked)} />{value === "lucrează" ? "lucrează" : ""}</label>
                        </td>
                      );
                    }
                    return <td key={role.code} className={value === "—" ? "muted" : ""}>{value}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </div>
    </section>
  );
}
