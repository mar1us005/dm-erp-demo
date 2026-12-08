import React from "react";
import { Activity, Building2, Database, FileClock, Gauge, KeyRound, Landmark, MonitorSmartphone, ReceiptText, Server, ShieldCheck, Users as UsersIcon } from "lucide-react";
import { Hub, hubSection } from "../../components/Hub.jsx";
import { MaibAccess } from "../bank/MaibBank.jsx";
import { EFacturaSettings } from "../efactura/EFacturaSettings.jsx";
import { ServiceStatus } from "../service/ServiceStatus.jsx";
import { Backups } from "./Backups.jsx";
import { Devices } from "./Devices.jsx";
import { AllJournal, Traffic } from "./Journals.jsx";
import { OneCBase } from "./OneCBase.jsx";
import { Reset } from "./Reset.jsx";
import { ClosedPeriod, Rights, SecurityRules } from "./Rules.jsx";
import { System } from "./System.jsx";
import { Users } from "./Users.jsx";

/* Sectiunile ferestrei Administrare, pe grupe. Fiecare are un singur loc. */
export const ADMIN_SECTIONS = [
  { group: "Privire generală", items: [
    // Aceeasi pagina ca Service → Stare și sarcini: o singura pagina de stare.
    { code: "health", title: "Stare și sarcini", icon: Activity, view: () => <ServiceStatus /> },
  ] },
  { group: "Conexiuni", items: [
    { code: "maib", title: "maib business", icon: Landmark, view: () => <MaibAccess /> },
    { code: "efactura", title: "e-Factura", icon: ReceiptText, view: () => <EFacturaSettings /> },
    { code: "onec", title: "Baza 1C", icon: Database, view: () => <OneCBase /> },
  ] },
  { group: "Utilizatori și acces", items: [
    { code: "users", title: "Utilizatori", icon: UsersIcon, view: () => <Users /> },
    { code: "rights", title: "Drepturi pe roluri", icon: KeyRound, view: () => <Rights /> },
    { code: "devices", title: "Dispozitive", icon: MonitorSmartphone, view: () => <Devices /> },
  ] },
  { group: "Reguli", items: [
    { code: "rules", title: "Securitate și perioadă", icon: ShieldCheck, view: () => <div className="admin-stack"><SecurityRules /><ClosedPeriod /></div> },
  ] },
  { group: "Jurnale", items: [
    { code: "journal", title: "Jurnal de operațiuni", icon: FileClock, view: (params) => <AllJournal filter={params} /> },
    { code: "traffic", title: "Trafic", icon: Gauge, view: () => <Traffic /> },
  ] },
  { group: "Server", items: [
    { code: "server", title: "Server și copii", icon: Server, view: () => <div className="admin-stack"><System /><Backups /><section className="content danger-zone"><h2>Zonă periculoasă</h2><Reset /></section></div> },
  ] },
];

/* Sectiunea ceruta, sau prima daca nu exista una cu acel cod. */
export const adminSection = (code) => hubSection(ADMIN_SECTIONS, code);

/* Administrare: o singura fereastra, cu sectiunile in stanga si continutul in dreapta. */
export function AdminHub({ tab, asked, params }) {
  return <Hub title="Administrare" icon={Building2} groups={ADMIN_SECTIONS} tab={tab} asked={asked} params={params} label="Secțiunile administrării" />;
}
