import React, { useEffect, useMemo, useState } from "react";

export const ITEMS = "application/x-dm-items";
export const GROUP = "application/x-dm-group";
export const NO_GROUP = "none";

/** Numarul de elemente din grupa, cu tot cu subgrupele ei. */
export function totals(groups) {
  const own = new Map(groups.map((g) => [g.id, g.count ?? 0]));
  const kids = new Map();
  groups.forEach((g) => kids.set(g.parent ?? null, [...(kids.get(g.parent ?? null) ?? []), g.id]));
  const sum = new Map();
  const walk = (id) => {
    const value = (own.get(id) ?? 0) + (kids.get(id) ?? []).reduce((acc, child) => acc + walk(child), 0);
    sum.set(id, value);
    return value;
  };
  (kids.get(null) ?? []).forEach(walk);
  return sum;
}

const plain = (text) => String(text ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/** Grupele care se vad la cautare: cele potrivite si toti parintii lor (ca sa se vada calea). */
export function matching(groups, text) {
  const words = plain(text).split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  const byId = new Map(groups.map((g) => [g.id, g]));
  const shown = new Set();
  groups.forEach((group) => {
    if (!words.every((word) => plain(group.name).includes(word))) return;
    let node = group;
    const seen = new Set();
    while (node && !seen.has(node.id)) {
      seen.add(node.id);
      shown.add(node.id);
      node = byId.get(node.parent ?? null);
    }
  });
  return shown;
}

/** Parintii unei grupe, ca sa fie deschisi cand grupa e aleasa. */
export function ancestors(groups, id) {
  const byId = new Map(groups.map((g) => [g.id, g]));
  const found = [];
  let node = byId.get(byId.get(id)?.parent ?? null);
  while (node && !found.includes(node.id)) {
    found.push(node.id);
    node = byId.get(node.parent ?? null);
  }
  return found;
}

function useOpen(storageKey) {
  const [open, setOpen] = useState(() => {
    try {
      return new Set(JSON.parse(localStorage.getItem(storageKey) || "[]"));
    } catch {
      return new Set();
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(storageKey, JSON.stringify([...open]));
    } catch {
      /* fara memorie locala arborele porneste strans */
    }
  }, [open, storageKey]);
  return [open, setOpen];
}

/**
 * Arborele de grupe. Subgrupele sunt ascunse pana deschizi grupa; arborele tine minte ce ai lasat deschis.
 * Cautarea arata grupele potrivite cu calea lor. Clic dreapta: actiuni. Se pot trage elemente din lista pe o grupa,
 * iar o grupa peste alta devine subgrupa ei; pe radacina devine grupa principala.
 */
export function Tree({ groups, selected, onSelect, rootTitle, onContextMenu, onDropItems, onDropGroup, badge, extra, storageKey = "dm-tree" }) {
  const [open, setOpen] = useOpen(storageKey);
  const [over, setOver] = useState(undefined);
  const [text, setText] = useState("");
  const counts = useMemo(() => totals(groups), [groups]);
  const shown = useMemo(() => matching(groups, text), [groups, text]);
  const children = (parent) => groups
    .filter((g) => (g.parent ?? null) === parent && (!shown || shown.has(g.id)))
    .sort((a, b) => a.name.localeCompare(b.name, "ro"));
  const menu = (group) => (onContextMenu ? (event) => { event.stopPropagation(); onContextMenu(event, group); } : undefined);
  const toggle = (id) => setOpen((set) => { const next = new Set(set); if (next.has(id)) next.delete(id); else next.add(id); return next; });

  // Grupa aleasa (de exemplu din cautare sau din lista) are parintii deschisi.
  useEffect(() => {
    if (selected == null || selected === NO_GROUP) return;
    const up = ancestors(groups, selected);
    if (up.some((id) => !open.has(id))) setOpen((set) => new Set([...set, ...up]));
  }, [selected, groups]);

  const dropZone = (target) => ({
    onDragOver: (event) => {
      const types = event.dataTransfer.types;
      if (types.includes(ITEMS) || types.includes(GROUP)) {
        event.preventDefault();
        event.dataTransfer.dropEffect = "move";
        setOver(target);
      }
    },
    onDragLeave: () => setOver((current) => (current === target ? undefined : current)),
    onDrop: (event) => {
      event.preventDefault();
      event.stopPropagation();
      setOver(undefined);
      const items = event.dataTransfer.getData(ITEMS);
      const group = event.dataTransfer.getData(GROUP);
      if (items) onDropItems?.(target, JSON.parse(items));
      else if (group && Number(group) !== target) onDropGroup?.(Number(group), target);
    },
  });

  const branch = (parent, depth) =>
    children(parent).map((group) => {
      const hasKids = children(group.id).length > 0;
      const isOpen = Boolean(shown) || open.has(group.id);
      return (
        <React.Fragment key={group.id}>
          <div
            role="treeitem"
            aria-expanded={hasKids ? isOpen : undefined}
            className={["node", selected === group.id && "active", over === group.id && "drop", depth === 0 && "top"].filter(Boolean).join(" ")}
            style={{ paddingLeft: 4 + depth * 14 }}
            draggable={Boolean(onDropGroup)}
            onDragStart={(event) => { event.dataTransfer.setData(GROUP, String(group.id)); event.dataTransfer.effectAllowed = "move"; }}
            onClick={() => { onSelect(group.id); if (hasKids && !open.has(group.id)) toggle(group.id); }}
            onContextMenu={menu(group)}
            title={group.name}
            {...dropZone(group.id)}
          >
            <button
              type="button"
              className="twisty"
              tabIndex={-1}
              aria-label={isOpen ? "Strânge" : "Desfă"}
              style={{ visibility: hasKids ? "visible" : "hidden" }}
              onClick={(event) => { event.stopPropagation(); toggle(group.id); }}
            >
              {isOpen ? "▾" : "▸"}
            </button>
            <span className="label">{group.name}</span>
            {badge?.(group)}
            {counts.get(group.id) > 0 && <span className="count">{counts.get(group.id)}</span>}
          </div>
          {isOpen && branch(group.id, depth + 1)}
        </React.Fragment>
      );
    });

  return (
    <div className="tree-wrap">
      {groups.length > 8 && (
        <div className="tree-search">
          <input type="search" aria-label="Caută grupa" placeholder="Caută grupa" value={text} onChange={(e) => setText(e.target.value)} />
          {!text && open.size > 0 && <button type="button" className="link" onClick={() => setOpen(new Set())} title="Strânge toate grupele">Strânge</button>}
        </div>
      )}
      <div className="tree" role="tree" onContextMenu={menu(null)}>
        <div
          role="treeitem"
          className={["node root", selected === null && "active", over === null && "drop"].filter(Boolean).join(" ")}
          onClick={() => onSelect(null)}
          onContextMenu={menu(null)}
          {...dropZone(null)}
        >
          <span className="label">{rootTitle}</span>
        </div>
        {extra && !text && (
          <div
            role="treeitem"
            className={["node extra", selected === extra.id && "active", over === extra.id && "drop"].filter(Boolean).join(" ")}
            onClick={() => onSelect(extra.id)}
            {...dropZone(extra.id)}
          >
            <span className="label">{extra.title}</span>
            {extra.count > 0 && <span className="count warn">{extra.count}</span>}
          </div>
        )}
        {branch(null, 0)}
        {shown && shown.size === 0 && <p className="muted tree-none">Nicio grupă pentru „{text}”.</p>}
      </div>
    </div>
  );
}
