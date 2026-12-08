import React, { useMemo } from "react";
import { BookOpen, FileUp, Landmark, Wallet } from "lucide-react";
import { Hub } from "../../components/Hub.jsx";
import { BankImport } from "./BankImport.jsx";
import { BankJournal } from "./BankJournal.jsx";
import { MaibBank } from "./MaibBank.jsx";

/* Banca intr-o singura fereastra: conturile si soldurile, jurnalul de banca si importul unui extras din fisier. */
export function BankHub({ tab, asked }) {
  const groups = useMemo(() => [{ group: "Bancă", items: [
    { code: "accounts", title: "Conturi și solduri", icon: Wallet, view: () => <MaibBank /> },
    { code: "journal", title: "Jurnal bancă", icon: BookOpen, view: () => <BankJournal /> },
    { code: "import", title: "Import din fișier", icon: FileUp, view: () => <BankImport /> },
  ] }], []);
  return <Hub title="Bancă" icon={Landmark} groups={groups} tab={tab} asked={asked} label="Secțiunile băncii" name="bank" />;
}
