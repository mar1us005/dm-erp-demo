import { rankRows } from "../lib/search.js";
import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { appZoom } from "../lib/display.js";

const LIMIT = 40;
/* Potrivirile pentru textul scris, cu motorul comun de cautare (greseli, sinonime, cod pe scurt); cele mai bune primele. */
export function matchOptions(options, text, limit = LIMIT) {
  if (!String(text ?? "").trim()) return options.slice(0, limit);
  return rankRows(options, text, ["label", "hint"]).slice(0, limit);
}

/** Alegere cu cautare pentru liste mari (produse, parteneri): scrii codul sau o parte din denumire, sagetile aleg, Enter confirma. */
export function Picker({ options, value, onChange, placeholder = "Alege", disabled = false, label, emptyLabel }) {
  const id = useId();
  const input = useRef(null);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [current, setCurrent] = useState(0);
  const [box, setBox] = useState(null);
  const selected = options.find((option) => String(option.value) === String(value ?? ""));
  const matches = useMemo(() => (open ? matchOptions(options, text) : []), [open, options, text]);

  const place = () => {
    const screen = input.current?.getBoundingClientRect();
    if (!screen) return;
    // Lista se aseaza in pixelii aplicatiei; la marimea 125% pozitiile de pe ecran se impart la 1,25.
    const zoom = appZoom();
    const rect = { left: screen.left / zoom, top: screen.top / zoom, bottom: screen.bottom / zoom, width: screen.width / zoom };
    const viewport = window.innerHeight / zoom;
    const below = viewport - rect.bottom;
    setBox({ left: rect.left, width: Math.max(rect.width, 320), ...(below < 260 ? { bottom: viewport - rect.top + 4 } : { top: rect.bottom + 4 }) });
  };
  const start = () => {
    if (disabled) return;
    place();
    setText("");
    setCurrent(0);
    setOpen(true);
  };
  const choose = (option) => {
    onChange(option ? String(option.value) : "");
    setOpen(false);
    setText("");
  };
  useEffect(() => {
    if (!open) return undefined;
    const close = () => setOpen(false);
    window.addEventListener("resize", close);
    return () => window.removeEventListener("resize", close);
  }, [open]);

  const onKey = (event) => {
    if (!open && (event.key === "ArrowDown" || event.key === "Enter")) { event.preventDefault(); start(); return; }
    if (!open) return;
    if (event.key === "ArrowDown") { event.preventDefault(); setCurrent((i) => Math.min(i + 1, matches.length - 1)); }
    else if (event.key === "ArrowUp") { event.preventDefault(); setCurrent((i) => Math.max(i - 1, 0)); }
    else if (event.key === "Enter") { event.preventDefault(); if (matches[current]) choose(matches[current]); }
    else if (event.key === "Escape") { event.preventDefault(); setOpen(false); setText(""); }
    else if (event.key === "Tab") setOpen(false);
  };

  return (
    <span className="picker">
      <input
        ref={input}
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-activedescendant={open && matches[current] ? `${id}-${current}` : undefined}
        aria-autocomplete="list"
        value={open ? text : selected?.label ?? ""}
        placeholder={open ? "Scrie codul sau denumirea" : placeholder}
        disabled={disabled}
        onFocus={start}
        onClick={() => !open && start()}
        onChange={(e) => { setText(e.target.value); setCurrent(0); if (!open) start(); }}
        onKeyDown={onKey}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
      />
      {open && box && (
        <ul className="picker-list" id={`${id}-list`} role="listbox" style={{ position: "fixed", ...box }}>
          {emptyLabel && !text && (
            <li role="option" aria-selected={false} className="picker-empty" onMouseDown={(e) => { e.preventDefault(); choose(null); }}>{emptyLabel}</li>
          )}
          {matches.map((option, index) => (
            <li
              key={option.value}
              id={`${id}-${index}`}
              role="option"
              aria-selected={index === current}
              className={index === current ? "active" : ""}
              onMouseEnter={() => setCurrent(index)}
              onMouseDown={(e) => { e.preventDefault(); choose(option); }}
            >
              <span>{option.label}</span>
              {option.hint && <small>{option.hint}</small>}
            </li>
          ))}
          {!matches.length && <li className="picker-none" aria-disabled="true">Nimic găsit pentru „{text}”.</li>}
          {matches.length === LIMIT && <li className="picker-none" aria-disabled="true">Scrie mai mult ca să restrângi lista.</li>}
        </ul>
      )}
    </span>
  );
}
