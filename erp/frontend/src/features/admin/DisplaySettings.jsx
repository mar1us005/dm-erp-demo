import React, { useState } from "react";
import { Bell, Columns3, Download, Eye, Keyboard, LayoutPanelTop, Palette, Play, Search, Table2, Type, Upload, UserCog } from "lucide-react";
import { ContextMenu } from "../../components/ContextMenu.jsx";
import { Dialog } from "../../components/Dialog.jsx";
import { ACCENT_SWATCH, DEFAULTS, OPTIONS, PRESETS, apply, clean, localScale, presetOf, remember, setLocalScale } from "../../lib/display.js";
import { request } from "../../lib/api.js";
import { compile, variablesFor } from "../../lib/columns.js";
import { isAdmin } from "../../layout/menus.js";
import { useRefs } from "../../state/refs.js";
import { ColumnSettings } from "./ColumnSettings.jsx";
import { KeySettings } from "./KeySettings.jsx";

/* Grupele ferestrei. Fiecare optiune: [cheie, eticheta]. „keys”, „columns” si „profile” au ecranul lor. */
export const GROUPS = [
  { code: "look", title: "Aspect", icon: Palette, options: [["theme", "Tema"], ["accent", "Culoarea de accent"], ["corners", "Colțuri"], ["motion", "Animații"]] },
  { code: "text", title: "Text și mărime", icon: Type, options: [["scale", "Mărimea interfeței"], ["font", "Fontul"], ["weight", "Grosimea textului"], ["tablefont", "Textul din tabele"], ["digits", "Cifrele din tabele"], ["numfmt", "Sumele pe ecran"]] },
  { code: "tables", title: "Tabele", icon: Table2, options: [["density", "Densitatea"], ["zebra", "Rânduri alternante"], ["gridlines", "Linii între coloane"], ["highlight", "Rândul ales"], ["rowhover", "Rândul de sub mouse"], ["stickyhead", "Antetul rămâne sus"], ["wrapnames", "Denumirile lungi"]] },
  { code: "bars", title: "Bare și meniuri", icon: LayoutPanelTop, options: [["toolbar", "Bara de butoane"], ["buttons", "Mărimea butoanelor"], ["menuhover", "Meniul se deschide"], ["tabsplace", "Filele ferestrelor"], ["statusbar", "Bara de jos"], ["shortcuts", "Scurtăturile de taste"]] },
  { code: "start", title: "Pornire și tipărire", icon: Play, options: [["start", "La pornire se deschide"], ["printlang", "Limba propusă la tipărire"]] },
  { code: "sound", title: "Sunete și notificări", icon: Bell, options: [["scansound", "Sunet la scanare"], ["bellsound", "Sunet la o notificare nouă"], ["bellevery", "Notificările se verifică"]] },
  { code: "access", title: "Accesibilitate", icon: Eye, options: [["focusring", "Conturul de focus"], ["underline", "Legături subliniate"]] },
  { code: "keys", title: "Taste", icon: Keyboard, options: [] },
  { code: "columns", title: "Coloane proprii", icon: Columns3, options: [] },
  { code: "profile", title: "Profil", icon: UserCog, options: [] },
];
const THEME_THUMB = { light: ["#f4f5f7", "#1c1c1e"], dark: ["#1c1c1e", "#f4f5f7"], auto: ["#f4f5f7", "#1c1c1e"], night: ["#f4f5f7", "#1c1c1e"], contrast: ["#ffffff", "#000000"] };

/** Optiunile care se potrivesc cu textul cautat, din toate grupele: [grupa, cheie, eticheta]. */
export function findOptions(text) {
  const needle = text.trim().toLowerCase();
  if (!needle) return [];
  return GROUPS.flatMap((group) => group.options
    .filter(([key, title]) => `${title} ${group.title} ${OPTIONS[key].map(([, label]) => label).join(" ")}`.toLowerCase().includes(needle))
    .map(([key, title]) => [group.title, key, title]));
}

/** Mută un rând din listă cu un pas, fără să iasă din ea. */
export function moved(list, index, step) {
  const to = index + step;
  if (to < 0 || to >= list.length) return list;
  const next = [...list];
  [next[index], next[to]] = [next[to], next[index]];
  return next;
}

function Option({ name, title, prefs, pick, onMenu }) {
  const changed = prefs[name] !== DEFAULTS[name];
  return (
    <div className="display-group" onContextMenu={(event) => onMenu(event, name)}>
      <span className="display-label">{title}{changed && <i className="changed-dot" title="Schimbat față de implicit" />}</span>
      <div className={name === "theme" ? "theme-cards" : "chips"} role="radiogroup" aria-label={title}>
        {OPTIONS[name].map(([code, label]) => {
          const on = prefs[name] === code;
          if (name === "theme") {
            const [back, ink] = THEME_THUMB[code];
            const split = code === "auto" || code === "night";
            return (
              <button key={code} type="button" role="radio" aria-checked={on} className={on ? "theme-card on" : "theme-card"} onClick={() => pick(name, code)}>
                <span className="thumb" style={{ background: split ? `linear-gradient(90deg, ${back} 50%, ${ink} 50%)` : back, borderColor: code === "contrast" ? ink : "transparent" }} aria-hidden="true">
                  <i style={{ background: split ? "#8a8a8f" : ink, width: "70%" }} /><i style={{ background: split ? "#8a8a8f" : ink, width: "45%", opacity: 0.55 }} />
                </span>
                {label}
              </button>
            );
          }
          return (
            <button key={code} type="button" role="radio" aria-checked={on} className={on ? "chip on" : "chip"} onClick={() => pick(name, code)}>
              {name === "accent" && <span className="swatch" style={{ background: ACCENT_SWATCH[code] }} aria-hidden="true" />}
              {label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/* Un tabel mic si cateva butoane, desenate cu stilurile adevarate: arata pe loc efectul fiecarei alegeri. */
function Preview() {
  return (
    <aside className="display-preview" aria-label="Previzualizare">
      <span className="display-label">Previzualizare</span>
      <div className="scroll preview-table">
        <table>
          <thead><tr><th>Produs</th><th className="num">Stoc</th><th className="num">Preț</th></tr></thead>
          <tbody>
            <tr><td>Laptop 15</td><td className="num">4</td><td className="num">12.450,00</td></tr>
            <tr className="picked"><td>Monitor 24</td><td className="num">12</td><td className="num">2.400,00</td></tr>
            <tr><td>Cablu HDMI</td><td className="num">60</td><td className="num">85,00</td></tr>
            <tr><td>Tastatură</td><td className="num">18</td><td className="num">410,00</td></tr>
          </tbody>
        </table>
      </div>
      <div className="preview-buttons">
        <button type="button" className="primary" tabIndex={-1}>Salvează</button>
        <button type="button" tabIndex={-1}>Anulează</button>
      </div>
      <p className="preview-line"><button type="button" className="link" tabIndex={-1}>Deschide documentul</button> <kbd>Alt+N</kbd></p>
    </aside>
  );
}

function ListEditor({ title, rows, label, onChange, empty }) {
  return (
    <div className="display-list">
      <span className="display-label">{title}</span>
      {rows.length === 0 && <p className="muted small">{empty}</p>}
      <ul>
        {rows.map((row, index) => (
          <li key={label(row)}>
            <span>{label(row)}</span>
            <button type="button" className="arrow" aria-label={`Mută „${label(row)}” mai sus`} disabled={index === 0} onClick={() => onChange(moved(rows, index, -1))}>↑</button>
            <button type="button" className="arrow" aria-label={`Mută „${label(row)}” mai jos`} disabled={index === rows.length - 1} onClick={() => onChange(moved(rows, index, 1))}>↓</button>
            <button type="button" className="link danger" onClick={() => onChange(rows.filter((_, at) => at !== index))}>Scoate</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Fisier → Setari afisare: afisarea, tastele si coloanele utilizatorului curent, pastrate pe cont. */
export function DisplaySettings({ current, onClose, onSaved, pinned = [], onPinned, startup = [], onStartup }) {
  const refs = useRefs();
  const [prefs, setPrefs] = useState(() => ({ ...clean(current), scale: localScale() ?? clean(current).scale }));
  const [onlyHere, setOnlyHere] = useState(Boolean(localScale()));
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [group, setGroup] = useState("look");
  const [search, setSearch] = useState("");
  const [menu, setMenu] = useState(null);
  const base = clean(current);
  const show = (next) => apply({ ...next, columns: base.columns });
  const pick = (key, value) => setPrefs((previous) => {
    const next = { ...previous, [key]: value };
    // Coloanele se scriu pe rand, deci ajung in liste abia la salvare; restul se vede pe loc.
    if (key !== "columns") show(next);
    return next;
  });
  const merge = (values) => setPrefs((previous) => { const next = { ...previous, ...values }; show(next); return next; });
  const cancel = () => { apply(current); onClose(); };
  const body = () => ({
    ...prefs, scale: onlyHere ? base.scale : prefs.scale,
    columns: prefs.columns.filter((column) => column.title.trim() && column.formula.trim()),
  });
  const save = async (asDefault = false) => {
    try {
      setBusy(true);
      setError("");
      const saved = clean(await request(`/api/me/display/${asDefault ? "?as_default=1" : ""}`, { method: "PUT", body: body() }));
      setLocalScale(onlyHere ? prefs.scale : "");
      apply(saved);
      remember(saved);
      onSaved(saved);
      if (asDefault) setNotice("Conturile noi vor porni cu aceste setări.");
      else onClose();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const changed = JSON.stringify({ ...prefs, scale: onlyHere ? base.scale : prefs.scale }) !== JSON.stringify(base) || onlyHere !== Boolean(localScale()) || (onlyHere && prefs.scale !== localScale());
  // O coloana cu formula gresita sau fara nume nu se poate salva: s-ar pierde fara ca omul sa stie.
  const badColumn = prefs.columns.some((column) => !column.title.trim() || !column.formula.trim()
    || compile(column.formula, variablesFor(column.list, column.formula).map((v) => v.name)).error);
  const active = GROUPS.find((item) => item.code === group);
  const found = findOptions(search);
  const optionMenu = (event, name) => {
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY, items: [{ label: "Revino la implicit", disabled: prefs[name] === DEFAULTS[name], onSelect: () => pick(name, DEFAULTS[name]) }] });
  };
  const resetGroup = () => merge(Object.fromEntries(active.options.map(([key]) => [key, DEFAULTS[key]])));
  const toFile = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(body(), null, 2)], { type: "application/json" }));
    link.download = "setari-afisare-dm.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  const fromFile = async (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    try {
      const loaded = clean(JSON.parse(await file.text()));
      setPrefs(loaded);
      show(loaded);
      setError("");
      setNotice("Setările din fișier sunt încărcate. Apasă „Salvează” ca să le păstrezi.");
    } catch {
      setError("Fișierul nu conține setări de afișare DM.");
    }
  };

  return (
    <Dialog
      title="Setări afișare"
      size="display-settings"
      onClose={cancel}
      footer={(
        <>
          <button type="button" className="link" onClick={() => merge({ ...DEFAULTS, columns: prefs.columns, keys: prefs.keys })}>Revino la implicit peste tot</button>
          <span className="spacer" />
          <button type="button" onClick={cancel}>Anulează</button>
          {!busy && (badColumn || !changed) && <span className="muted save-hint" role="status">{badColumn ? "Corectează coloanele marcate" : "Nimic de salvat"}</span>}
          <button type="button" className="primary" disabled={busy || !changed || badColumn} onClick={() => save()}>{busy ? "Se salvează…" : "Salvează"}</button>
        </>
      )}
    >
      <div className="display-layout">
        <nav className="display-nav" aria-label="Grupe de setări">
          <label className="display-search"><Search size={14} aria-hidden="true" /><input aria-label="Caută o setare" placeholder="Caută o setare" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
          {GROUPS.map((item) => (
            <button key={item.code} type="button" aria-current={!search && item.code === group ? "page" : undefined} onClick={() => { setSearch(""); setGroup(item.code); }}>
              <item.icon size={15} aria-hidden="true" /> {item.title}
            </button>
          ))}
        </nav>
        <div className="display-pane">
          {error && <p className="error" role="alert">{error}</p>}
          {notice && <p className="notice" role="status">{notice}</p>}
          {search ? (
            <>
              {found.length === 0 && <p className="muted">Nicio setare nu se potrivește cu „{search}”.</p>}
              {found.map(([where, key, title]) => <Option key={key} name={key} title={`${title} · ${where}`} prefs={prefs} pick={pick} onMenu={optionMenu} />)}
            </>
          ) : (
            <>
              <header className="card-head">
                <h3>{active.title}</h3>
                {active.options.length > 0 && <button type="button" className="link" disabled={active.options.every(([key]) => prefs[key] === DEFAULTS[key])} onClick={resetGroup}>Revino la implicit aici</button>}
              </header>
              {group === "look" && (
                <div className="display-group">
                  <span className="display-label">Aspect gata făcut</span>
                  <div className="chips" role="radiogroup" aria-label="Aspect gata făcut">
                    {PRESETS.map(([name, values]) => <button key={name} type="button" role="radio" aria-checked={presetOf(prefs) === name} className={presetOf(prefs) === name ? "chip on" : "chip"} onClick={() => merge(values)}>{name}</button>)}
                  </div>
                </div>
              )}
              {active.options.map(([key, title]) => <Option key={key} name={key} title={title} prefs={prefs} pick={pick} onMenu={optionMenu} />)}
              {group === "text" && <label className="check"><input type="checkbox" checked={onlyHere} onChange={(e) => setOnlyHere(e.target.checked)} />Mărimea se aplică doar pe acest calculator</label>}
              {group === "bars" && onPinned && <ListEditor title="Comenzile tale din bara rapidă" rows={pinned} label={(row) => row} onChange={onPinned} empty="Clic dreapta pe o comandă din meniu → „Pune în bara rapidă”." />}
              {group === "start" && onStartup && <ListEditor title="Ferestre deschise la fiecare pornire" rows={startup} label={(row) => row.title} onChange={onStartup} empty="Clic dreapta pe fila unei ferestre → „Deschide la pornire”." />}
              {group === "keys" && <KeySettings keys={prefs.keys} onChange={(keys) => pick("keys", keys)} />}
              {group === "columns" && <ColumnSettings columns={prefs.columns} onChange={(columns) => pick("columns", columns)} />}
              {group === "profile" && (
                <div className="display-profile">
                  <button type="button" onClick={toFile}><Download size={15} aria-hidden="true" /> Salvează setările ca fișier</button>
                  <label className="file-button"><Upload size={15} aria-hidden="true" /> Încarcă din fișier<input type="file" accept=".json,application/json" onChange={fromFile} /></label>
                  {isAdmin(refs?.me) && <button type="button" disabled={busy || badColumn} onClick={() => save(true)}>Fă-le implicite pentru conturile noi</button>}
                </div>
              )}
            </>
          )}
        </div>
        {(search || (group !== "keys" && group !== "columns")) && <Preview />}
      </div>
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </Dialog>
  );
}
