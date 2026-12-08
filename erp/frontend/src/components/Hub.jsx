import React, { useEffect, useState } from "react";
import { listPref, setListPref } from "../lib/listPrefs.js";

/** Sectiunea ceruta, sau prima daca nu exista una cu acel cod. */
export function hubSection(groups, code) {
  const all = groups.flatMap((group) => group.items);
  return all.find((item) => item.code === code) ?? all[0];
}

/**
 * O fereastra cu sectiuni: lista in stanga, continutul in dreapta. groups: [{ group, items: [{ code, title, icon, view }] }].
 * `tab` alege sectiunea; `asked` se schimba la fiecare cerere, ca aceeasi sectiune sa poata fi ceruta din nou.
 */
export function Hub({ title, icon: Glyph, groups, tab, asked, label, params, name = "" }) {
  const [code, setCode] = useState(() => hubSection(groups, tab ?? (name ? listPref(`hub-${name}`, "tab", "") : "")).code);
  const choose = (next) => {
    setCode(next);
    if (name) setListPref(`hub-${name}`, "tab", next);
  };
  useEffect(() => { if (tab) setCode(hubSection(groups, tab).code); }, [tab, asked, groups]);
  const current = hubSection(groups, code);
  return (
    <div className="admin-hub">
      <nav className="admin-nav" aria-label={label}>
        <p className="admin-title">{Glyph && <Glyph size={16} aria-hidden="true" />} {title}</p>
        {groups.map((section) => (
          <div key={section.group} role="group" aria-label={section.group}>
            <p className="admin-group">{section.group}</p>
            {section.items.map((item) => (
              <button key={item.code} type="button" aria-current={item.code === current.code ? "page" : undefined} onClick={() => choose(item.code)}>
                <item.icon size={16} aria-hidden="true" /> {item.title}
              </button>
            ))}
          </div>
        ))}
      </nav>
      <div className="admin-pane" key={`${current.code}-${tab === current.code ? asked ?? "" : ""}`}>{current.view(tab === current.code ? params : undefined)}</div>
    </div>
  );
}
