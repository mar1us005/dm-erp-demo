import React, { useMemo } from "react";
import { ClipboardList, MonitorSmartphone, ScanBarcode } from "lucide-react";
import { Hub } from "../../components/Hub.jsx";
import { CountWindow } from "../counting/CountWindow.jsx";
import { ScanQueue } from "./ScanQueue.jsx";

function ScannerScreen({ onOpen }) {
  return (
    <section className="content full scrolling">
      <div className="card stack">
        <h3>Ecranul de scaner</h3>
        <p className="muted">Aceeași aplicație, doar cu numărarea și documentele de scanat, pentru telefon sau terminal. Butonul „DM” de acolo aduce înapoi.</p>
        <div><button type="button" className="primary" onClick={onOpen}>Deschide ecranul de scaner</button></div>
      </div>
    </section>
  );
}

/* Depozit: scanare — documentele trimise la depozit, inventarierea pe scaner si ecranul pentru terminal. */
export function ScanHub({ tab, asked, onScanner }) {
  const groups = useMemo(() => [{ group: "Depozit", items: [
    { code: "queue", title: "De scanat", icon: ScanBarcode, view: () => <ScanQueue /> },
    { code: "counts", title: "Inventariere pe scaner", icon: ClipboardList, view: () => <CountWindow /> },
    { code: "screen", title: "Ecranul de scaner", icon: MonitorSmartphone, view: () => <ScannerScreen onOpen={onScanner} /> },
  ] }], [onScanner]);
  return <Hub title="Depozit: scanare" icon={ScanBarcode} groups={groups} tab={tab} asked={asked} label="Secțiunile de scanare" name="scan" />;
}
