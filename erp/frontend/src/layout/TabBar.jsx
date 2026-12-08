import React, { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { ChevronLeft, ChevronRight, LayoutList, Pin } from "lucide-react";
import { dirtyKeys, shortTitle, watchDirty, windowIcon } from "../lib/windows.js";
import { ICONS } from "./MenuBar.jsx";

let stamp = 0;
const version = () => stamp;
const subscribe = (listener) => watchDirty(() => { stamp += 1; listener(); });

/**
 * Bara de file a ferestrelor deschise: pictograma felului, titlul scurt, punct pe cele cu modificari nesalvate.
 * Fila activa e adusa mereu in vedere; la multe ferestre apar sagetile de la capete si lista cu cautare.
 * Clic cu rotita inchide fila; filele se pot trage ca sa-si schimbe ordinea.
 */
export function TabBar({ windows, active, side, fixed = [], onActivate, onClose, onMenu, onMove }) {
  const box = useRef(null);
  const [overflow, setOverflow] = useState(false);
  const [listing, setListing] = useState(false);
  const [text, setText] = useState("");
  const [dragged, setDragged] = useState(null);
  useSyncExternalStore(subscribe, version);
  const dirty = dirtyKeys();

  useEffect(() => {
    const node = box.current;
    if (!node) return undefined;
    const measure = () => setOverflow(node.scrollWidth > node.clientWidth + 2);
    measure();
    const watcher = new ResizeObserver(measure);
    watcher.observe(node);
    return () => watcher.disconnect();
  }, [windows.length]);
  useEffect(() => {
    box.current?.querySelector(".tab.active")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [active, windows.length]);
  useEffect(() => {
    if (!listing) return undefined;
    const away = (event) => { if (!event.target.closest?.(".tab-list, .tab-all")) setListing(false); };
    const key = (event) => { if (event.key === "Escape") setListing(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", key); };
  }, [listing]);

  const scroll = (step) => box.current?.scrollBy({ left: step * Math.max(200, box.current.clientWidth * 0.6), behavior: "smooth" });
  const needle = text.trim().toLowerCase();
  const found = windows.filter((w) => !needle || w.title.toLowerCase().includes(needle));
  const glyph = (w) => { const Glyph = ICONS[windowIcon(w.view)]; return Glyph ? <Glyph size={14} aria-hidden="true" /> : null; };

  return (
    <div className="tabs-row">
      {overflow && <button type="button" className="tab-arrow" aria-label="File spre stânga" onClick={() => scroll(-1)}><ChevronLeft size={15} aria-hidden="true" /></button>}
      <div className="tabs" role="tablist" aria-label="Ferestre deschise" ref={box}>
        {windows.map((w) => (
          <span
            key={w.key} className={["tab", w.key === active && "active", w.key === side && "side", dragged === w.key && "dragged"].filter(Boolean).join(" ")}
            draggable onDragStart={(event) => { setDragged(w.key); event.dataTransfer.effectAllowed = "move"; event.dataTransfer.setData("text/plain", w.key); }}
            onDragOver={(event) => { if (dragged && dragged !== w.key) event.preventDefault(); }}
            onDrop={(event) => { event.preventDefault(); if (dragged) onMove(dragged, w.key); setDragged(null); }}
            onDragEnd={() => setDragged(null)}
            onContextMenu={(event) => onMenu(event, w)}
            onAuxClick={(event) => { if (event.button === 1) { event.preventDefault(); onClose(w.key); } }}
          >
            <button role="tab" aria-selected={w.key === active} title={w.title} onClick={() => onActivate(w.key)}>
              {glyph(w)}<span>{shortTitle(w)}</span>
              {dirty.has(w.key) && <span className="tab-dirty" title="Are modificări nesalvate" aria-label="nesalvat" />}
              {fixed.includes(w.key) && <Pin size={10} className="tab-pin" aria-label="se deschide la pornire" />}
            </button>
            <button className="x" aria-label={`Închide ${w.title}`} onClick={() => onClose(w.key)}>×</button>
          </span>
        ))}
      </div>
      {overflow && <button type="button" className="tab-arrow" aria-label="File spre dreapta" onClick={() => scroll(1)}><ChevronRight size={15} aria-hidden="true" /></button>}
      {windows.length > 1 && (
        <button type="button" className="tab-all" aria-haspopup="dialog" aria-expanded={listing} title="Toate ferestrele" onClick={() => { setText(""); setListing(!listing); }}>
          <LayoutList size={15} aria-hidden="true" /> {windows.length}
        </button>
      )}
      {listing && (
        <div className="tab-list" role="dialog" aria-label="Toate ferestrele">
          <input type="search" autoFocus aria-label="Caută fereastra" placeholder="Caută fereastra" value={text} onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && found[0]) { onActivate(found[0].key); setListing(false); } }} />
          <div className="tab-list-rows">
            {found.map((w) => (
              <button key={w.key} type="button" aria-current={w.key === active ? "true" : undefined} onClick={() => { onActivate(w.key); setListing(false); }}>
                {glyph(w)}<span>{w.title}</span>{dirty.has(w.key) && <span className="tab-dirty" aria-label="nesalvat" />}
              </button>
            ))}
            {!found.length && <p className="muted">Nicio fereastră cu acest nume.</p>}
          </div>
        </div>
      )}
    </div>
  );
}
