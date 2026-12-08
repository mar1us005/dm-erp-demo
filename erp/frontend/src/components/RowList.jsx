import React, { useEffect, useRef, useState } from "react";
import { nextRow, pickRows } from "../features/catalog/directoryActions.js";
import { useRemembered } from "../lib/listPrefs.js";
import { blankMenu, keyAction, keyHint, listMenu, markParts } from "../lib/rowList.js";
import { printSheet } from "../lib/printSheet.js";
import { copyItems, copyText } from "../lib/tableMenu.js";
import { ContextMenu, longPress } from "./ContextMenu.jsx";
import { describe, save, tableCells } from "./TableMenu.jsx";

const tools = { copy: copyText, save };
const NONE = new Set();

/** Tipareste un tabel dat ca text (randul 0 e antetul), pe foaia comuna din lib/printSheet.js. */
export const printTable = (title, cells) => printSheet(title, cells);

/**
 * O lista cu randuri curate: selectie (si multipla), acelasi meniu la clic dreapta si la „⋯”, aceleasi taste.
 * Lista spune doar ce stie sa faca: open(row), create(), copy(row), rename(row), remove(rows), canRemove(row), extra(row, group).
 * `name` e numele listei: cu el se tin minte coloanele ascunse (clic dreapta pe antet). `title` apare pe lista tiparita.
 * Intoarce: row(r) pentru <tr>, area pentru cutia tabelului, keys pentru sectiune, more(r) pentru celula „⋯”,
 * bar (actiunile in bloc), hint (legenda tastelor) si menu, de desenat.
 */
export function useRowList({ rows, name = "", title = "Listă", open, create, copy, rename, remove, canRemove, extra, newLabel = "Nou" }) {
  const box = useRef(null);
  const [picked, setPicked] = useState(() => new Set());
  const [at, setAt] = useState(null);
  const [menu, setMenu] = useState(null);
  const [hidden, setHidden] = useRemembered(name || "list", "hidden", []);
  const current = rows.find((r) => r.id === at) ?? null;
  const chosen = rows.filter((r) => picked.has(r.id));
  const node = (id) => box.current?.querySelector(`[data-row="${id}"]`);
  const select = (id) => { setAt(id); setPicked(new Set(id == null ? [] : [id])); };
  const tableCopies = () => {
    const table = box.current?.querySelector("table");
    if (!table) return [];
    const cells = tableCells(table);
    return [...copyItems({ table: cells }, tools), ...(cells.length > 1 ? [{ label: "Tipărește lista", onSelect: () => printTable(title, cells) }] : [])];
  };
  const menuFor = (row, group, copies = []) => listMenu({ row, group, open, rename, create, copy, remove, canRemove, newLabel, copies, extra: extra?.(row, group) ?? [] });

  const showMenu = (x, y, row, cell) => {
    const group = picked.has(row.id) && picked.size > 1 ? chosen : [row];
    if (group.length === 1) select(row.id);
    const line = node(row.id);
    const copies = line ? [...copyItems({ ...describe(line, cell), table: [] }, tools), ...tableCopies()] : [];
    setMenu({ x, y, items: menuFor(row, group, copies) });
  };
  const fromKeyboard = () => {
    if (!current) return;
    const place = node(current.id)?.getBoundingClientRect();
    showMenu((place?.left ?? 200) + 40, place?.bottom ?? 200, current);
  };
  // Clic dreapta pe antet: ce coloane se vad. Prima ramane mereu.
  const columnMenu = (event) => {
    const heads = [...event.target.closest("tr").children];
    const items = heads.map((head, index) => ({ head, index: index + 1 }))
      .filter(({ head, index }) => index > 1 && !head.classList.contains("more-cell") && head.textContent.trim())
      .map(({ head, index }) => ({
        label: head.textContent.replace(/[↑↓]/g, "").trim(), checked: !hidden.includes(index),
        onSelect: () => setHidden(hidden.includes(index) ? hidden.filter((n) => n !== index) : [...hidden, index]),
      }));
    if (!items.length) return;
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY, items: [...items, ...(hidden.length ? ["-", { label: "Arată toate coloanele", onSelect: () => setHidden([]) }] : [])] });
  };

  const row = (r, className = "") => ({
    "data-row": r.id,
    className: [className, picked.has(r.id) && "picked"].filter(Boolean).join(" ") || undefined,
    onMouseDown: (event) => { if (event.shiftKey) event.preventDefault(); },
    onClick: (event) => {
      if (event.target.closest("input, select, textarea, button, a")) return;
      setPicked((set) => pickRows(rows, set, at, r.id, { ctrl: event.ctrlKey || event.metaKey, shift: event.shiftKey }));
      if (!event.shiftKey) setAt(r.id);
    },
    onDoubleClick: (event) => {
      if (event.target.closest("input, select, textarea, button, [data-inline]")) return;
      open?.(r);
    },
    onContextMenu: (event) => {
      if (event.target.closest("input, textarea, select")) return;
      event.preventDefault();
      showMenu(event.clientX, event.clientY, r, event.target.closest("td"));
    },
    ...longPress((event) => showMenu(event.clientX, event.clientY, r)),
  });

  const area = {
    ref: box,
    tabIndex: 0,
    "data-list": name || undefined,
    onContextMenu: (event) => {
      if (event.defaultPrevented || event.target.closest("tr[data-row], input, textarea, select")) return;
      if (name && event.target.closest("thead")) { columnMenu(event); return; }
      if (event.target.closest("button")) return;
      const items = blankMenu({ create, newLabel, copies: tableCopies() });
      if (!items.length) return;
      event.preventDefault();
      setMenu({ x: event.clientX, y: event.clientY, items });
    },
  };

  const keys = (event) => {
    if (menu || event.defaultPrevented || event.target.closest("[role='dialog'], .context-menu")) return;
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f") {
      const search = event.currentTarget.querySelector('input[type="search"]');
      if (search) { event.preventDefault(); search.focus(); search.select(); }
      return;
    }
    // Din cautare, sagetile, Enter si Insert lucreaza pe lista; restul tastelor raman ale campului.
    const inSearch = event.target.matches?.('input[type="search"]');
    if (inSearch ? !["ArrowDown", "ArrowUp", "Enter", "Insert"].includes(event.key) : event.target.closest("input, select, textarea, button")) return;
    const action = keyAction(event);
    const step = { down: 1, up: -1 }[action];
    if (step) {
      event.preventDefault();
      const next = nextRow(rows, at, step);
      select(next);
      if (next != null) requestAnimationFrame(() => node(next)?.scrollIntoView({ block: "nearest" }));
      return;
    }
    const act = {
      all: rows.length ? () => setPicked(new Set(rows.map((r) => r.id))) : null,
      open: current && open ? () => open(current) : null,
      new: create ? () => create() : null,
      copy: current && copy ? () => copy(current) : null,
      rename: current && rename ? () => rename(current) : null,
      delete: remove && (chosen.length || current) ? () => {
        const allowed = (chosen.length ? chosen : [current]).filter(canRemove ?? (() => true));
        if (allowed.length) remove(allowed);
      } : null,
      menu: fromKeyboard,
    }[action];
    if (act) {
      event.preventDefault();
      act();
    }
  };

  const more = (r, label = "") => (
    <td className="more-cell">
      <button
        type="button" className="more" aria-label={`Acțiuni${label ? `: ${label}` : ""}`} title="Acțiuni"
        onClick={(event) => {
          const place = event.currentTarget.getBoundingClientRect();
          showMenu(place.left, place.bottom + 2, r);
        }}
      >⋯</button>
    </td>
  );

  const clear = () => setPicked(new Set());
  const bulk = chosen.length > 1 ? menuFor(chosen[0], chosen).filter((item) => item !== "-") : [];
  const bar = chosen.length > 1 ? (
    <div className="bulk-bar" role="toolbar" aria-label="Acțiuni pe rândurile alese">
      <b>{chosen.length} alese</b>
      {bulk.map((item) => <button key={item.label} type="button" className={item.danger ? "ghost danger" : "ghost"} disabled={item.disabled} onClick={item.onSelect}>{item.label}</button>)}
      <button type="button" className="ghost" onClick={clear}>Renunță</button>
    </div>
  ) : null;
  const rule = name && hidden.length ? hidden.map((n) => `[data-list="${name}"] :is(th, td):not([colspan]):nth-child(${Number(n)})`).join(",") : "";

  return {
    row, area, keys, more, picked, chosen, current, select, clear, bar,
    hint: keyHint({ open, create, copy, rename, remove }),
    menu: (
      <>
        {rule && <style>{`${rule}{display:none}`}</style>}
        {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      </>
    ),
  };
}

/**
 * Stergere care se poate anula: randurile dispar imediat, iar stergerea adevarata se face peste cateva secunde,
 * daca omul nu apasa „Anulează”. La inchiderea ferestrei se face pe loc.
 */
export function useUndo(delay = 6000) {
  const [pending, setPending] = useState(null);
  const live = useRef(null);
  const finish = () => {
    const job = live.current;
    if (!job) return;
    clearTimeout(job.timer);
    live.current = null;
    setPending(null);
    job.run();
  };
  const later = (rows, run, label) => {
    finish();
    const job = { ids: new Set(rows.map((row) => row.id)), label, run };
    job.timer = setTimeout(finish, delay);
    live.current = job;
    setPending(job);
  };
  const undo = () => {
    clearTimeout(live.current?.timer);
    live.current = null;
    setPending(null);
  };
  useEffect(() => () => {
    const job = live.current;
    if (!job) return;
    clearTimeout(job.timer);
    live.current = null;
    job.run();
  }, []);
  return {
    hidden: pending?.ids ?? NONE,
    later,
    toast: pending ? (
      <div className="undo-toast" role="status">
        <span>{pending.label}</span>
        <button type="button" className="link" onClick={undo}>Anulează</button>
      </div>
    ) : null,
  };
}

/** Textul cu bucatile gasite de cautare evidentiate. */
export function Mark({ text, find }) {
  return markParts(text, find).map((part, index) => (part.hit ? <mark key={index}>{part.text}</mark> : <React.Fragment key={index}>{part.text}</React.Fragment>));
}

/** Panoul de detalii din dreapta listei; latimea se trage cu mouse-ul si se tine minte. */
export function DetailPane({ label, children }) {
  const [width, setWidth] = useRemembered("detail", "width", 280);
  const [live, setLive] = useState(null);
  const drag = (event) => {
    event.preventDefault();
    const from = event.clientX;
    const start = live ?? width;
    let last = start;
    const move = (e) => { last = Math.min(560, Math.max(220, start + from - e.clientX)); setLive(last); };
    const stop = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", stop);
      setWidth(last);
      setLive(null);
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", stop);
  };
  return (
    <aside className="row-detail" aria-label={label} style={{ width: live ?? width }}>
      <div className="detail-grip" role="separator" aria-orientation="vertical" aria-label="Lățimea panoului" onMouseDown={drag} />
      {children}
    </aside>
  );
}

/** Text care se schimba pe loc: dublu clic (sau F2 din lista) il face camp, Enter salveaza, Esc renunta. */
export function InlineText({ value, editing, onStart, onSave, onCancel, label, maxLength = 100, type = "text", find = "", empty = "—" }) {
  const closed = useRef(false);
  const shown = String(value ?? "");
  if (!editing) {
    closed.current = false;
    return <span data-inline onDoubleClick={(event) => { event.stopPropagation(); onStart(); }}>{shown ? <Mark text={shown} find={find} /> : empty}</span>;
  }
  // Enter, Esc si iesirea din camp pot veni una dupa alta; conteaza doar prima.
  const finish = (text, keep) => {
    if (closed.current) return;
    closed.current = true;
    if (keep && text !== shown && (text || type !== "text")) onSave(text);
    else onCancel();
  };
  return (
    <input
      className={`inline-edit ${type === "number" ? "short" : ""}`.trim()} type={type} aria-label={label} defaultValue={shown} maxLength={maxLength} autoFocus
      onFocus={(event) => event.target.select()}
      onBlur={(event) => finish(event.target.value.trim(), true)}
      onKeyDown={(event) => {
        if (event.key === "Enter") { event.preventDefault(); finish(event.currentTarget.value.trim(), true); }
        if (event.key === "Escape") { event.stopPropagation(); finish("", false); }
      }}
    />
  );
}
