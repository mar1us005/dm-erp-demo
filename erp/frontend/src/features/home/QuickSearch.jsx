import React, { useEffect, useRef, useState } from "react";
import { ChevronRight, FileText, Hash, Package, Search, Users } from "lucide-react";
import { request } from "../../lib/api.js";
import { useRefs } from "../../state/refs.js";
import { GROUPS, flatten, matchCommands } from "./homeData.js";
import { shownDate } from "../../lib/dateText.js";

const ICON = { commands: ChevronRight, products: Package, serials: Hash, partners: Users, documents: FileText };
const EMPTY = { products: [], serials: [], partners: [], documents: [] };

/* Cautarea rapida (Ctrl+K): comenzile din meniuri, apoi produse, serii, parteneri si documente; sagetile aleg, Enter deschide. */
export function QuickSearch({ commands = [], onClose }) {
  const refs = useRefs();
  const [text, setText] = useState("");
  const [results, setResults] = useState(EMPTY);
  const [current, setCurrent] = useState(0);
  const input = useRef(null);

  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => {
    if (text.trim().length < 2) { setResults(EMPTY); return undefined; }
    let live = true;
    const timer = setTimeout(() => {
      request(`/api/search/?q=${encodeURIComponent(text.trim())}`)
        .then((data) => { if (live) { setResults(data); setCurrent(0); } })
        .catch(() => live && setResults(EMPTY));
    }, 180);
    return () => { live = false; clearTimeout(timer); };
  }, [text]);

  const shown = { ...results, commands: text.trim().length < 2 ? [] : matchCommands(commands, text) };
  const rows = flatten(shown);
  const typeTitle = (code) => refs.types.find((t) => t.code === code)?.title ?? code;
  const describe = ({ group, item }) => ({
    commands: [item.title, item.path],
    products: [item.name, item.code],
    serials: [item.number, item.product],
    partners: [item.name, item.fiscal_code],
    documents: [`${typeTitle(item.doc_type)} ${item.number}`, [shownDate(item.date), item.partner].filter(Boolean).join(", ")],
  }[group]);

  const choose = ({ group, item }) => {
    onClose();
    if (group === "commands") item.run();
    if (group === "products") refs.actions.products();
    if (group === "serials") refs.actions.serials();
    if (group === "partners") refs.actions.clientCard(item);
    if (group === "documents") refs.openDocument(item.doc_type, item.id);
  };

  const onKey = (event) => {
    if (event.key === "Escape") onClose();
    else if (event.key === "ArrowDown" && rows.length) { event.preventDefault(); setCurrent((i) => (i + 1) % rows.length); }
    else if (event.key === "ArrowUp" && rows.length) { event.preventDefault(); setCurrent((i) => (i - 1 + rows.length) % rows.length); }
    else if (event.key === "Enter" && rows[current]) { event.preventDefault(); choose(rows[current]); }
  };

  let index = -1;
  return (
    <div className="palette-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Căutare rapidă">
        <label className="palette-input">
          <Search size={18} aria-hidden="true" />
          <input ref={input} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey}
            placeholder="Comandă, produs, serie, partener sau număr de document" aria-label="Caută" aria-controls="palette-results"
            aria-activedescendant={rows[current] ? `palette-${current}` : undefined} />
          <kbd>Esc</kbd>
        </label>
        <div className="palette-results" id="palette-results" role="listbox">
          {text.trim().length < 2 && <p className="muted palette-hint">Scrie cel puțin două litere.</p>}
          {text.trim().length >= 2 && !rows.length && <p className="muted palette-hint">Nu am găsit nimic pentru „{text.trim()}”.</p>}
          {GROUPS.map(([group, title]) => {
            const items = shown[group] ?? [];
            if (!items.length) return null;
            const Icon = ICON[group];
            return (
              <section key={group}>
                <h3>{title}</h3>
                {items.map((item) => {
                  index += 1;
                  const mine = index;
                  const [main, side] = describe({ group, item });
                  return (
                    <div key={`${group}-${item.id}`} id={`palette-${mine}`} role="option" aria-selected={mine === current}
                      className={mine === current ? "palette-row active" : "palette-row"}
                      onMouseEnter={() => setCurrent(mine)} onClick={() => choose({ group, item })}>
                      <Icon size={16} aria-hidden="true" />
                      <span className="palette-main">{main}</span>
                      {side && <span className="palette-side">{side}</span>}
                      {group === "commands" && item.keys && <kbd>{item.keys}</kbd>}
                    </div>
                  );
                })}
              </section>
            );
          })}
        </div>
      </div>
    </div>
  );
}
