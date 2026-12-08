import React, { useEffect, useRef, useState } from "react";
import {
  AppWindow, ArrowDownToLine, ArrowLeft, ArrowLeftRight, ArrowRight, Columns2, Layers, RotateCcw, X, BookOpen, Landmark, ArrowUpFromLine, Banknote, Barcode, Bell, Bookmark, ClipboardList, Copy, FilePlus2, FileText, HandCoins, PackagePlus,
  Receipt, ScanBarcode, Undo2, Wrench, Building2, CalendarDays, ChevronRight, FileSignature, History, House, Info, List, Lock, LogOut,
  MonitorDown, MonitorSmartphone, Moon, Package, Pin, Search, Settings, SlidersHorizontal, Sun, Tags, User, Users, Wallet,
  CheckCircle2, RefreshCw, ShieldAlert, ShieldCheck,
} from "lucide-react";
import { ContextMenu } from "../components/ContextMenu.jsx";
import { Logo } from "../components/Logo.jsx";
import { keyLabel } from "../lib/keys.js";

/* Notificarile de la clopotel: pictograma si tonul fiecarui fel (rosu = ceva nu merge, galben = de vazut curand,
   violet = te asteapta o lucrare). */
const NOTICE_LOOK = {
  scanned: [ScanBarcode, "work"], warehouse: [Package, "work"], onec: [RefreshCw, "bad"], efactura: [Receipt, "bad"],
  https: [ShieldAlert, "bad"], contracts: [FileSignature, "soon"],
};

export const ICONS = {
  window: AppWindow, columns: Columns2, layers: Layers, close: X, next: ArrowRight, previous: ArrowLeft, reopen: RotateCcw,
  home: House, search: Search, history: History, calendar: CalendarDays, building: Building2, transfer: ArrowLeftRight,
  display: SlidersHorizontal, settings: Settings, info: Info, lock: Lock, logout: LogOut, install: MonitorDown,
  book: BookOpen, bank: Landmark, receipt: Receipt, bill: FileText, offer: FilePlus2, bookmark: Bookmark, inbox: PackagePlus, clipboard: ClipboardList, wrench: Wrench,
  cashIn: ArrowDownToLine, cashOut: ArrowUpFromLine, undo: Undo2, copy: Copy, scan: ScanBarcode, coins: HandCoins, cash: Banknote,
  package: Package, tags: Tags, barcode: Barcode, users: Users, contract: FileSignature, wallet: Wallet, list: List,
};

function Item({ item, pinned, onRun, onMenu }) {
  const [sub, setSub] = useState(false);
  const Glyph = ICONS[item.icon];
  const label = (
    <>
      <span className="item-label">{Glyph && <Glyph size={15} aria-hidden="true" />}{item.title}{pinned && <Pin size={11} className="pin-mark" aria-label="în bara rapidă" />}</span>
      {item.items ? <ChevronRight size={14} aria-hidden="true" /> : item.note ? <kbd>{item.note}</kbd> : item.keys && <kbd>{item.keys}</kbd>}
    </>
  );
  if (!item.items) {
    return <button role="menuitem" aria-current={item.current ? "true" : undefined} onClick={() => onRun(item)} onContextMenu={(event) => onMenu(event, item)}>{label}</button>;
  }
  return (
    <div className="submenu" onMouseEnter={() => setSub(true)} onMouseLeave={() => setSub(false)} onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setSub(false); }}>
      <button role="menuitem" aria-haspopup="menu" aria-expanded={sub} onClick={() => setSub(!sub)}>{label}</button>
      {sub && (
        <div className="dropdown side" role="menu">
          {item.items.map((child, index) => <button key={index} role="menuitem" onClick={() => onRun(child)}><span>{child.title}</span></button>)}
        </div>
      )}
    </div>
  );
}

/* Meniul TN: text simplu, un clic deschide, trecerea cu mouse-ul muta meniul deschis.
   Clic dreapta pe o comanda o pune in bara rapida; clic pe nume arata contul; clopotelul arata ce te asteapta. */
export function MenuBar({
  menus, onHome, company, user, role = "", device = "", onAccount, onLock, onLogout, dark = false, onToggleTheme,
  notices = [], onNotice, onHideNotice, onDisplay, pinned = [], onPin, askOpen = 0, hover = false,
}) {
  const [open, setOpen] = useState(null);
  const [menu, setMenu] = useState(null);
  const ref = useRef(null);
  useEffect(() => {
    const close = (event) => { if (!ref.current?.contains(event.target)) setOpen(null); };
    const escape = (event) => { if (event.key === "Escape") setOpen(null); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", escape); };
  }, []);
  // Tasta de meniu (implicit F10) deschide primul meniu; de acolo se merge cu sagetile.
  const focusFirst = () => setTimeout(() => ref.current?.querySelector(".menus .dropdown [role=menuitem]")?.focus(), 30);
  useEffect(() => {
    if (!askOpen || !menus.length) return;
    setOpen(menus[0].title);
    focusFirst();
  }, [askOpen]);
  const keys = (event) => {
    const titles = menus.map((entry) => entry.title);
    const at = titles.indexOf(open);
    if (at < 0) return;
    const side = event.target.closest?.(".dropdown.side");
    const scope = side ?? ref.current.querySelector(".menus .dropdown");
    const items = [...scope.querySelectorAll(side ? "[role=menuitem]" : ":scope > [role=menuitem], :scope > .submenu > [role=menuitem]")];
    const index = items.indexOf(document.activeElement);
    const move = (next) => { event.preventDefault(); items[(next + items.length) % items.length]?.focus(); };
    const jump = (step) => { event.preventDefault(); setOpen(titles[(at + step + titles.length) % titles.length]); focusFirst(); };
    if (event.key === "ArrowDown") move(index + 1);
    else if (event.key === "ArrowUp") move(index < 0 ? items.length - 1 : index - 1);
    else if (event.key === "Home") move(0);
    else if (event.key === "End") move(items.length - 1);
    else if (event.key === "ArrowRight") {
      if (!side && document.activeElement?.getAttribute("aria-haspopup")) {
        event.preventDefault();
        const parent = document.activeElement;
        if (parent.getAttribute("aria-expanded") !== "true") parent.click();
        setTimeout(() => parent.parentElement.querySelector(".dropdown.side [role=menuitem]")?.focus(), 30);
      } else jump(1);
    } else if (event.key === "ArrowLeft") {
      if (side) { event.preventDefault(); side.parentElement.querySelector(":scope > [role=menuitem]")?.focus(); } else jump(-1);
    }
  };
  const run = (item) => { setOpen(null); item.run(); };
  const pinMenu = (event, item) => {
    event.preventDefault();
    if (!onPin || item.pinnable === false) return;
    const isPinned = pinned.includes(item.title);
    setMenu({ x: event.clientX, y: event.clientY, items: [
      { label: "Deschide", onSelect: () => run(item) },
      "-",
      { label: isPinned ? "Scoate din bara rapidă" : "Pune în bara rapidă", onSelect: () => onPin(item.title) },
    ] });
  };
  const noticeMenu = (event, notice) => {
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY, items: [
      { label: "Deschide", onSelect: () => { setOpen(null); onNotice?.(notice); } },
      { label: "Ascunde până mâine", onSelect: () => onHideNotice?.(notice) },
    ] });
  };
  const pick = (action) => () => { setOpen(null); action?.(); };
  return (
    <nav className="menubar" ref={ref} aria-label="Meniu principal" onKeyDown={keys}>
      <button className="brand" aria-label="Pagina principală" onClick={onHome}><Logo size={26} /></button>
      {company && <span className="company">{company}</span>}
      <div className="menus">
        {menus.map((item) => (
          <div key={item.title} className="menu">
            <button
              className={open === item.title ? "active" : ""}
              aria-expanded={open === item.title}
              onClick={() => setOpen(open === item.title ? null : item.title)}
              onMouseEnter={() => (open || hover) && setOpen(item.title)}
            >
              {item.title}
            </button>
            {open === item.title && (
              <div className="dropdown" role="menu">
                {item.items.map((entry, i) => (entry.separator
                  ? <hr key={i} />
                  : entry.heading
                    ? <div key={i} className="heading">{entry.heading}</div>
                    : <Item key={i} item={entry} pinned={pinned.includes(entry.title)} onRun={run} onMenu={pinMenu} />))}
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="session">
        <div className="menu notices">
          <button
            aria-label={notices.length ? `Notificări: ${notices.length}` : "Nicio notificare"} title="Notificări"
            aria-expanded={open === "notices"} onClick={() => setOpen(open === "notices" ? null : "notices")}
          >
            <Bell size={16} aria-hidden="true" />{notices.length > 0 && <span className="count-badge">{notices.length}</span>}
          </button>
          {open === "notices" && (
            <div className="dropdown right pop notice-pop" role="menu" aria-label="Notificări">
              <header className="pop-head">
                <strong>Notificări</strong>
                {notices.length > 0 && <span className="muted">{notices.length} de rezolvat</span>}
              </header>
              {notices.length === 0 ? (
                <div className="pop-empty">
                  <CheckCircle2 size={22} aria-hidden="true" />
                  <strong>Nimic nu te așteaptă</strong>
                  <span className="muted">Aici apar documentele venite de la depozit, sincronizările cu 1C și facturile cu probleme.</span>
                </div>
              ) : (
                <div className="notice-list">
                  {notices.map((notice, index) => {
                    const [Icon, tone] = NOTICE_LOOK[notice.kind] ?? [Bell, "work"];
                    return (
                      <button
                        key={`${notice.kind}-${notice.doc ?? index}`} role="menuitem" className={`notice-item t-${tone}`}
                        onClick={() => { setOpen(null); onNotice?.(notice); }} onContextMenu={(event) => noticeMenu(event, notice)}
                      >
                        <span className="notice-icon" aria-hidden="true"><Icon size={16} /></span>
                        <span className="notice-text">{notice.text}</span>
                        <ChevronRight size={15} className="notice-go" aria-hidden="true" />
                      </button>
                    );
                  })}
                </div>
              )}
              {notices.length > 0 && <footer className="pop-foot">Clic dreapta pe o notificare ca s-o ascunzi până mâine.</footer>}
            </div>
          )}
        </div>
        {onToggleTheme && (
          <button aria-label={dark ? "Tema luminoasă" : "Tema întunecată"} title={dark ? "Tema luminoasă" : "Tema întunecată"} onClick={onToggleTheme}>
            {dark ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
          </button>
        )}
        <div className="menu user-menu">
          <button className="account" title="Contul tău" aria-expanded={open === "user"} onClick={() => setOpen(open === "user" ? null : "user")}>
            <span className="avatar" aria-hidden="true">{(user || "?").slice(0, 1).toUpperCase()}</span>{user}
          </button>
          {open === "user" && (
            <div className="dropdown right pop user-pop" role="menu" aria-label="Contul tău">
              <div className="user-head">
                <span className="avatar big" aria-hidden="true">{(user || "?").slice(0, 1).toUpperCase()}</span>
                <div className="user-names">
                  <strong>{user}</strong>
                  {role && <span>{role}</span>}
                  {device && <span className="muted">{device}</span>}
                </div>
              </div>
              <button role="menuitem" className="pop-item" onClick={pick(() => onAccount?.("profile"))}><User size={16} aria-hidden="true" /><span>Contul meu</span></button>
              <button role="menuitem" className="pop-item" onClick={pick(() => onAccount?.("security"))}><ShieldCheck size={16} aria-hidden="true" /><span>Parola și securitatea</span></button>
              <button role="menuitem" className="pop-item" onClick={pick(() => onAccount?.("devices"))}><MonitorSmartphone size={16} aria-hidden="true" /><span>Dispozitivele mele</span></button>
              {onDisplay && (
                <button role="menuitem" className="pop-item" onClick={pick(onDisplay)}>
                  <SlidersHorizontal size={16} aria-hidden="true" /><span>Setări afișare</span>{keyLabel("display") && <kbd>{keyLabel("display")}</kbd>}
                </button>
              )}
              <hr />
              <button role="menuitem" className="pop-item" onClick={pick(onLock)}>
                <Lock size={16} aria-hidden="true" /><span>Blochează ecranul</span>{keyLabel("lock") && <kbd>{keyLabel("lock")}</kbd>}
              </button>
              <button role="menuitem" className="pop-item leave" onClick={pick(onLogout)}><LogOut size={16} aria-hidden="true" /><span>Ieșire</span></button>
            </div>
          )}
        </div>
      </div>
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </nav>
  );
}
