import React, { useState } from "react";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { when } from "../../lib/device.js";
import { confirmAction } from "../../components/Confirm.jsx";
import { Dialog } from "../../components/Dialog.jsx";
import { useRefs } from "../../state/refs.js";

const BLANK = { username: "", name: "", role: "operator", password: "" };

export function Users() {
  const refs = useRefs();
  const { rows, error, setError, reload } = useList("/api/users/");
  const roles = useList("/api/roles/").rows;
  const [form, setForm] = useState(BLANK);
  const [notice, setNotice] = useState("");
  const [password, setPassword] = useState(null);
  const [editing, setEditing] = useState(null);
  const [adding, setAdding] = useState(false);
  const set = (name) => (event) => setForm({ ...form, [name]: event.target.value });
  const attempt = async (work, done) => {
    setNotice("");
    try {
      await work();
      setError("");
      setNotice(done);
      reload();
    } catch (e) {
      setError(e.message);
    }
  };
  const add = (event) => {
    event.preventDefault();
    attempt(async () => {
      await request("/api/users/", { method: "POST", body: form });
      setForm(BLANK);
      setAdding(false);
    }, "Utilizatorul a fost creat.");
  };
  const change = (user, body, done) => attempt(() => request(`/api/users/${user.id}/`, { method: "PATCH", body }), done);
  const remove = async (user) => {
    if (await confirmAction({
      title: `Ștergi contul ${user.username}?`, message: "Doar un cont fără istoric de lucru poate fi șters. Altfel blochează-l.", confirm: "Șterge contul", danger: true,
    })) {
      attempt(() => request(`/api/users/${user.id}/`, { method: "DELETE" }), "Contul a fost șters.");
    }
  };
  const changeRole = async (user, role) => {
    const title = roles.find((r) => r.code === role)?.title ?? role;
    if (await confirmAction({ title: `Schimbi rolul lui ${user.username}?`, message: `Devine ${title}: vede și poate face doar ce permite rolul nou.`, confirm: "Schimbă rolul" })) {
      change(user, { role }, "Rolul a fost schimbat.");
    }
  };
  const block = async (user) => {
    if (!user.active || await confirmAction({
      title: `Blochezi contul ${user.username}?`, message: "Este deconectat imediat de pe toate dispozitivele și nu mai poate intra.", confirm: "Blochează", danger: true,
    })) {
      change(user, { active: !user.active }, user.active ? "Contul a fost blocat și deconectat." : "Contul a fost activat.");
    }
  };
  const reset2fa = async (user) => {
    if (await confirmAction({
      title: `Resetezi verificarea în doi pași pentru ${user.username}?`, message: "Folosește asta când și-a pierdut telefonul. La următoarea intrare o configurează din nou.", confirm: "Resetează", danger: true,
    })) {
      change(user, { reset_2fa: true }, "Verificarea în doi pași a fost resetată.");
    }
  };
  const saveEdit = (event) => {
    event.preventDefault();
    const { user, username, name } = editing;
    setEditing(null);
    change(user, { username, name }, "Datele contului au fost schimbate.");
  };
  const resetPassword = (user) => setPassword({ user, value: "" });
  const savePassword = (event) => {
    event.preventDefault();
    const { user, value } = password;
    setPassword(null);
    change(user, { password: value }, "Parola a fost schimbată.");
  };
  return (
    <section className="content full">
      <header className="card-head">
        <h2>Utilizatori</h2>
        <button type="button" className="primary" onClick={() => { setError(""); setNotice(""); setForm(BLANK); setAdding(true); }}>Utilizator nou</button>
      </header>
      {error && !adding && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      <div className="scroll fill">
        <table>
          <thead><tr><th>Utilizator</th><th>Nume</th><th>Rol</th><th>Stare</th><th>Doi pași</th><th className="num">Dispozitive</th><th>Ultima intrare</th><th>Acțiuni</th></tr></thead>
          <tbody>
            {rows.map((user) => (
              <tr key={user.id} onDoubleClick={() => setEditing({ user, username: user.username, name: user.name })}>
                <td>{user.username}</td>
                <td>{user.name}</td>
                <td>
                  <select aria-label={`Rol ${user.username}`} value={user.role ?? ""} onChange={(e) => changeRole(user, e.target.value)}>
                    {!user.role && <option value="">Fără rol</option>}
                    {roles.map((role) => <option key={role.code} value={role.code}>{role.title}</option>)}
                  </select>
                </td>
                <td>
                  <span className={user.active ? "pill-state good" : "pill-state bad"}>{user.active ? "Activ" : "Blocat"}</span>
                  {user.locked_until && new Date(user.locked_until) > new Date() && <span className="pill-state warn">blocat temporar</span>}
                </td>
                <td>{user.two_factor ? <span className="pill-state good">Pornită</span> : <span className="muted">Oprită</span>}</td>
                <td className="num">{user.sessions}</td>
                <td>{when(user.last_login)}</td>
                <td className="actions-cell">
                  <button className="ghost" onClick={() => setEditing({ user, username: user.username, name: user.name })}>Modifică</button>
                  <button className="ghost" onClick={() => resetPassword(user)}>Parolă nouă</button>
                  <button className="ghost" onClick={() => refs.actions.admin("journal", { user: user.username })}>Jurnal</button>
                  <button className="ghost" onClick={() => block(user)}>{user.active ? "Blochează" : "Activează"}</button>
                  {user.locked_until && new Date(user.locked_until) > new Date() && <button className="ghost" onClick={() => change(user, { unlock: true }, "Blocarea temporară a fost ridicată.")}>Deblochează</button>}
                  {user.two_factor && <button className="ghost" onClick={() => reset2fa(user)}>Resetează doi pași</button>}
                  <button className="ghost danger" onClick={() => remove(user)}>Șterge</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {adding && (
        <Dialog
          title="Utilizator nou"
          subtitle="Rolul hotărăște ce vede și ce poate face. Parola o schimbă el la prima intrare, din „Contul meu”."
          size="small"
          dirty={Boolean(form.username || form.name || form.password)}
          onClose={() => setAdding(false)}
          footer={<><button type="button" onClick={() => setAdding(false)}>Anulează</button><button className="primary" form="new-user-form">Creează utilizatorul</button></>}
        >
          {error && <p className="error" role="alert">{error}</p>}
          <form id="new-user-form" className="stack" onSubmit={add}>
            <label>Utilizator<input data-autofocus value={form.username} onChange={set("username")} autoComplete="off" required /></label>
            <label>Nume<input value={form.name} onChange={set("name")} autoComplete="off" /></label>
            <label>Rol
              <select value={form.role} onChange={set("role")}>
                {roles.map((role) => <option key={role.code} value={role.code}>{role.title}</option>)}
              </select>
            </label>
            <label>Parolă<input type="password" value={form.password} onChange={set("password")} autoComplete="new-password" minLength={10} required /></label>
          </form>
        </Dialog>
      )}
      {editing && (
        <Dialog
          title={`Modifică contul ${editing.user.username}`}
          subtitle="Numele de utilizator este cel cu care intră în DM. Istoricul de lucru rămâne al aceluiași cont."
          size="small"
          dirty={editing.username !== editing.user.username || editing.name !== editing.user.name}
          onClose={() => setEditing(null)}
          footer={<><button type="button" onClick={() => setEditing(null)}>Anulează</button><button className="primary" form="user-form" disabled={!editing.username.trim()}>Salvează</button></>}
        >
          <form id="user-form" className="stack" onSubmit={saveEdit}>
            <label>Utilizator
              <input data-autofocus autoComplete="off" required value={editing.username} onChange={(e) => setEditing({ ...editing, username: e.target.value })} />
            </label>
            <label>Nume
              <input autoComplete="off" value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
            </label>
          </form>
        </Dialog>
      )}
      {password && (
        <Dialog
          title={`Parolă nouă pentru ${password.user.username}`}
          subtitle="Minimum 10 caractere. Utilizatorul o folosește de la următoarea intrare."
          size="small"
          dirty={Boolean(password.value)}
          onClose={() => setPassword(null)}
          footer={<><button type="button" onClick={() => setPassword(null)}>Anulează</button><button className="primary" form="password-form" disabled={password.value.length < 10}>Schimbă parola</button></>}
        >
          <form id="password-form" onSubmit={savePassword}>
            <label>Parola nouă
              <input data-autofocus type="password" autoComplete="new-password" minLength={10} value={password.value} onChange={(e) => setPassword({ ...password, value: e.target.value })} />
            </label>
          </form>
        </Dialog>
      )}
    </section>
  );
}
