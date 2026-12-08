import React, { useEffect, useState } from "react";
import { ContextMenu } from "../components/ContextMenu.jsx";
import {
  ArrowDownToLine, ArrowLeftRight, BookmarkCheck, BookUser, CircleArrowDown, CircleArrowUp, ClipboardCheck, Cpu,
  FileDown, FilePlus2, FileSpreadsheet, FileText, House, Landmark, Package, Plus, ReceiptText, ScanBarcode, ScrollText, Star, Tags,
  Unplug, Users,
} from "lucide-react";
import { canCreate, canSee } from "./menus.js";
import { keyLabel } from "../lib/keys.js";

/* Bara de butoane, in ordinea lucrului: liste, jurnale, intrare si factura, acte, depozit, bani.
   Butoanele care creeaza un document au semnul „+” (create); celelalte deschid o lista sau un raport. */
function Tool({ icon: Glyph, title, label, keys, current, create, badge = 0, onClick, onContextMenu }) {
  const hint = badge ? `${title}: ${badge} de rezolvat` : title;
  return (
    <button
      className={`tool${current ? " current" : ""}${create ? " create" : ""}`} title={keys ? `${hint} (${keys})` : hint}
      aria-label={hint} aria-pressed={current || undefined} onClick={onClick} onContextMenu={onContextMenu}
    >
      {badge > 0 && <i className="tool-badge" aria-hidden="true">{badge > 99 ? "99+" : badge}</i>}
      <Glyph size={20} strokeWidth={1.7} aria-hidden="true" />
      <span aria-hidden="true">{label ?? title}</span>
    </button>
  );
}

function Group({ children }) {
  const items = React.Children.toArray(children).filter(Boolean);
  return items.length ? <div className="tool-group">{items}</div> : null;
}

/* Documentele din bara, pe grupe. Apar doar cele pe care rolul le poate crea. */
export const QUICK_DOCUMENTS = [
  [["receipt", "Intrare de marfă nouă", "Intrare", ArrowDownToLine], ["invoice", "Factură nouă", "Factură", ReceiptText]],
  [["offer", "Ofertă nouă", "Ofertă", FileText], ["proforma", "Cont de plată nou", "Cont", FileSpreadsheet],
    ["reservation", "Rezervare nouă", "Rezervare", BookmarkCheck]],
  [["assembly", "Asamblare nouă", "Asamblare", Cpu], ["disassembly", "Dezasamblare nouă", "Dezasamblare", Unplug],
    ["inventory", "Inventariere nouă", "Inventar", ClipboardCheck], ["transfer", "Transfer nou", "Transfer", ArrowLeftRight]],
  [["cash_in", "Încasare nouă", "Încasare", CircleArrowDown], ["cash_out", "Plată nouă", "Plată", CircleArrowUp]],
];
/* Documentele de zi cu zi stau la vedere; celelalte, sub „Alte documente”, ca bara sa nu aiba 11 butoane cu „+”. */
export const DAILY = ["receipt", "invoice", "cash_in", "cash_out"];

/** Documentele pe care rolul le poate crea, impartite: la vedere (in ordinea lucrului) si in meniul „Alte documente”. */
export function splitDocuments(can) {
  const all = QUICK_DOCUMENTS.flat().filter(([code]) => can(code));
  return { shown: all.filter(([code]) => DAILY.includes(code)), more: all.filter(([code]) => !DAILY.includes(code)) };
}

// Pe telefon (sub 760px) documentele noi stau toate sub un singur buton „Nou”.
const PHONE = "(max-width: 760px)";
function usePhone() {
  const [phone, setPhone] = useState(() => typeof window !== "undefined" && window.matchMedia?.(PHONE).matches);
  useEffect(() => {
    const query = window.matchMedia?.(PHONE);
    if (!query) return undefined;
    const follow = () => setPhone(query.matches);
    query.addEventListener?.("change", follow);
    return () => query.removeEventListener?.("change", follow);
  }, []);
  return phone;
}

const DOCUMENT_KEYS = { reservation: "reservation", invoice: "invoice", receipt: "receipt", transfer: "transfer", inventory: "inventory", cash_in: "cashIn", cash_out: "cashOut" };

export function QuickBar({ home, current, onHome, actions, openDocument, access, extra = [], onUnpin, waiting = {} }) {
  const [menu, setMenu] = useState(null);
  const phone = usePhone();
  const { shown, more } = splitDocuments((code) => canCreate(access, code));
  const docItem = ([code, title]) => ({ label: title, onSelect: () => openDocument(code), keys: DOCUMENT_KEYS[code] && keyLabel(DOCUMENT_KEYS[code]) });
  // Meniul se deschide sub buton, aliniat la stanga lui.
  const openList = (event, items) => {
    const box = event.currentTarget.getBoundingClientRect();
    setMenu({ x: box.left, y: box.bottom + 4, items });
  };
  const createTool = ([code, title, label, icon]) => (
    <Tool key={code} create icon={icon} title={title} label={label} keys={DOCUMENT_KEYS[code] && keyLabel(DOCUMENT_KEYS[code])} onClick={() => openDocument(code)} />
  );
  return (
    <div className="quickbar" role="toolbar" aria-label="Acțiuni rapide">
      <Group>
        <Tool icon={House} title="Acasă" current={home} onClick={onHome} />
        {/* Pe telefon „Nou” sta imediat dupa „Acasă”, ca sa se vada fara derulare. */}
        {phone && [...shown, ...more].length > 0 && <Tool icon={Plus} title="Document nou" label="Nou" onClick={(event) => openList(event, [...shown, ...more].map(docItem))} />}
      </Group>
      <Group>
        <Tool icon={Package} title="Produse" keys={keyLabel("products")} current={current === "products"} onClick={actions.products} />
        <Tool icon={Users} title="Agenți: clienți și furnizori" label="Agenți" keys={keyLabel("partners")} current={current === "partners"} onClick={actions.partners} />
        <Tool icon={Tags} title="Grilele de preț" label="Prețuri" current={current === "prices"} onClick={actions.prices} />
      </Group>
      <Group>
        <Tool icon={ScrollText} title="Jurnal general: toate documentele" label="Jurnal" keys={keyLabel("journal")} current={current === "journal-all"} onClick={() => actions.journal()} />
        <Tool icon={BookUser} title="Jurnal pe parteneri" label="Pe partener" keys={keyLabel("clientJournal")} current={current === "journal-clients"} onClick={() => actions.clientJournal()} />
        {canSee(access, "treasury") && <Tool icon={Landmark} title="Jurnal bancă" label="Bancă" keys={keyLabel("bankJournal")} current={current === "bank-journal"} onClick={actions.bankJournal} />}
        {/* Jurnalul e-Factura: facturile primite; cifra arata cate nu au inca intrare. */}
        {canSee(access, "incoming") && <Tool icon={FileDown} title="Jurnal e-Factura: facturi primite" label="e-Factura" badge={waiting.incoming ?? 0} current={current === "efactura-hub"} onClick={actions.incoming} />}
      </Group>
      {!phone && (
        <>
          <Group>{shown.filter(([code]) => code === "receipt" || code === "invoice").map(createTool)}</Group>
          <Group>
            {more.length > 0 && <Tool icon={FilePlus2} title="Alte documente noi: ofertă, cont, rezervare, asamblare, inventar, transfer" label="Alte documente" onClick={(event) => openList(event, more.map(docItem))} />}
          </Group>
          <Group>{shown.filter(([code]) => code === "cash_in" || code === "cash_out").map(createTool)}</Group>
        </>
      )}
      <Group>
        {/* Comenzile puse aici de utilizator, cu clic dreapta pe o comanda din meniu. */}
        {extra.map((item) => <Tool key={item.title} icon={Star} title={item.title} label={item.title.length > 14 ? `${item.title.slice(0, 13)}…` : item.title} onClick={item.run}
          onContextMenu={(event) => { event.preventDefault(); setMenu({ x: event.clientX, y: event.clientY, items: [{ label: "Deschide", onSelect: item.run }, "-", { label: "Scoate din bara rapidă", onSelect: () => onUnpin?.(item.title) }] }); }}
        />)}
      </Group>
      <Group>
        {/* Depozitarul nu creeaza documente: singurul lui buton este coada de scanat. */}
        {access.scans && !access.documents.length && <Tool icon={ScanBarcode} title="Documente de scanat" label="De scanat" current={current === "scan-queue"} onClick={actions.scanQueue} />}
      </Group>
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </div>
  );
}
