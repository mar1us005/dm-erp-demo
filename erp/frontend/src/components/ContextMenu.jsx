import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { appZoom } from "../lib/display.js";

/**
 * Meniu de clic dreapta sau de buton. items: { label, keys, onSelect, danger, disabled, checked } sau "-" pentru separator.
 * checked (true/false) pune o bifa in fata: optiunea e o alegere, nu o actiune.
 * Se inchide la Esc, la clic in afara lui, la derulare si dupa alegere. Sagetile muta selectia.
 */
export function ContextMenu({ x, y, items, onClose }) {
  const ref = useRef(null);
  const [place, setPlace] = useState(() => ({ left: x / appZoom(), top: y / appZoom() }));
  const actions = items.filter((item) => item !== "-" && !item.disabled);
  const checks = items.some((item) => item !== "-" && item.checked !== undefined);

  useLayoutEffect(() => {
    // Totul in pixelii aplicatiei: la marimea 125% mouse-ul si ecranul se impart la 1,25.
    const zoom = appZoom();
    const box = ref.current.getBoundingClientRect();
    const [width, height] = [box.width / zoom, box.height / zoom];
    setPlace({
      left: Math.max(8, Math.min(x / zoom, window.innerWidth / zoom - width - 8)),
      top: Math.max(8, Math.min(y / zoom, window.innerHeight / zoom - height - 8)),
    });
    ref.current.querySelector("button:not(:disabled)")?.focus();
  }, [x, y]);

  useEffect(() => {
    const away = (event) => { if (!ref.current?.contains(event.target)) onClose(); };
    const key = (event) => { if (event.key === "Escape") { event.stopPropagation(); onClose(); } };
    document.addEventListener("mousedown", away, true);
    document.addEventListener("keydown", key, true);
    window.addEventListener("scroll", onClose, true);
    window.addEventListener("resize", onClose);
    return () => {
      document.removeEventListener("mousedown", away, true);
      document.removeEventListener("keydown", key, true);
      window.removeEventListener("scroll", onClose, true);
      window.removeEventListener("resize", onClose);
    };
  }, [onClose]);

  const move = (event) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const buttons = [...ref.current.querySelectorAll("button:not(:disabled)")];
    const at = buttons.indexOf(document.activeElement);
    const next = event.key === "ArrowDown" ? (at + 1) % buttons.length : (at - 1 + buttons.length) % buttons.length;
    buttons[next]?.focus();
  };

  return (
    <div ref={ref} className="context-menu" role="menu" style={place} onKeyDown={move} onContextMenu={(e) => e.preventDefault()}>
      {items.map((item, index) => (item === "-"
        ? <hr key={`sep-${index}`} />
        : (
          <button
            key={item.label}
            role={item.checked === undefined ? "menuitem" : "menuitemcheckbox"}
            aria-checked={item.checked === undefined ? undefined : Boolean(item.checked)}
            className={item.danger ? "danger" : ""}
            disabled={item.disabled}
            onClick={() => { onClose(); item.onSelect(); }}
          >
            <span>{checks && <span className="check" aria-hidden="true">{item.checked ? "✓" : ""}</span>}{item.label}</span>
            {item.keys && <kbd>{item.keys}</kbd>}
          </button>
        )))}
      {actions.length === 0 && <p className="muted">Nicio acțiune.</p>}
    </div>
  );
}

/** Apasare lunga pe ecrane tactile: deschide acelasi meniu ca un clic dreapta. */
export function longPress(open, delay = 550) {
  let timer = null;
  const cancel = () => clearTimeout(timer);
  return {
    onTouchStart: (event) => {
      const touch = event.touches[0];
      const target = event.currentTarget;
      timer = setTimeout(() => open({ clientX: touch.clientX, clientY: touch.clientY, currentTarget: target, preventDefault() {} }), delay);
    },
    onTouchEnd: cancel,
    onTouchMove: cancel,
  };
}
