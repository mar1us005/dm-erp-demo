import React, { useMemo } from "react";
import { FileDown, FileUp, PlugZap, ReceiptText, Users } from "lucide-react";
import { Hub } from "../../components/Hub.jsx";
import { canSee, isAdmin } from "../../layout/menus.js";
import { useRefs } from "../../state/refs.js";
import { EFacturaOutgoing } from "./EFacturaOutgoing.jsx";
import { EFacturaPartners } from "./EFacturaPartners.jsx";
import { EFacturaSettings } from "./EFacturaSettings.jsx";
import { Incoming } from "./Incoming.jsx";

/** Sectiunile ferestrei e-Factura, dupa ce are voie rolul. Conexiunea o vede doar administratorul. */
export function efacturaSections(access) {
  const items = [
    canSee(access, "incoming") && { code: "incoming", title: "Facturi primite", icon: FileDown, view: () => <Incoming /> },
    canSee(access, "efactura") && { code: "outgoing", title: "Facturi trimise", icon: FileUp, view: () => <EFacturaOutgoing /> },
    canSee(access, "efactura") && { code: "partners", title: "Parteneri la SFS", icon: Users, view: () => <EFacturaPartners /> },
  ].filter(Boolean);
  return [
    ...(items.length ? [{ group: "Facturi", items }] : []),
    ...(isAdmin(access) ? [{ group: "Setări", items: [{ code: "access", title: "Conexiune", icon: PlugZap, view: () => <EFacturaSettings /> }] }] : []),
  ];
}

/* e-Factura intr-o singura fereastra: primite, trimise, partenerii la SFS si, pentru administrator, conexiunea. */
export function EFacturaHub({ tab, asked }) {
  const me = useRefs().me;
  const groups = useMemo(() => efacturaSections(me), [me]);
  return <Hub title="e-Factura" icon={ReceiptText} groups={groups} tab={tab} asked={asked} label="Secțiunile e-Factura" name="efactura" />;
}
