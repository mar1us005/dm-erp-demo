import React, { useMemo } from "react";
import { Building2, Hash, Warehouse } from "lucide-react";
import { Hub } from "../../components/Hub.jsx";
import { isAdmin } from "../../layout/menus.js";
import { useRefs } from "../../state/refs.js";
import { DocSettings } from "../desk/DocSettings.jsx";
import { CompanySettings } from "./CompanySettings.jsx";
import { Warehouses } from "./Warehouses.jsx";

/** Sectiunile ferestrei „Firma mea”. Numerotarea o vede doar administratorul. */
export function companySections(admin) {
  return [
    { group: "Firma", items: [
      { code: "company", title: "Datele firmei", icon: Building2, view: () => <CompanySettings /> },
      { code: "warehouses", title: "Depozite", icon: Warehouse, view: () => <Warehouses /> },
    ] },
    ...(admin ? [{ group: "Documente", items: [
      { code: "numbering", title: "Numerotare și tipărire", icon: Hash, view: () => <DocSettings /> },
    ] }] : []),
  ];
}

/* Firma mea: datele firmei, depozitele si numerotarea documentelor, intr-o singura fereastra. */
export function CompanyHub({ tab, asked }) {
  const admin = isAdmin(useRefs().me);
  const groups = useMemo(() => companySections(admin), [admin]);
  return <Hub title="Firma mea" icon={Building2} groups={groups} tab={tab} asked={asked} label="Secțiunile firmei" name="company" />;
}
