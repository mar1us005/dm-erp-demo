import React, { useMemo } from "react";
import { Landmark, ListTree, Scale, TrendingUp, Wallet } from "lucide-react";
import { Hub } from "../../components/Hub.jsx";
import { canSee } from "../../layout/menus.js";
import { useRefs } from "../../state/refs.js";
import { BankRules } from "../bank/BankRules.jsx";
import { Rates } from "../rates/Rates.jsx";
import { Categories } from "./Categories.jsx";
import { MoneySetup } from "./MoneySetup.jsx";

/** Sectiunile ferestrei „Bani”. Conturile, articolele si regulile le vede doar cine lucreaza cu banii. */
export function moneySections(treasury) {
  return [
    ...(treasury ? [{ group: "Conturi", items: [
      { code: "accounts", title: "Conturi și case", icon: Landmark, view: () => <MoneySetup /> },
      { code: "categories", title: "Articole", icon: ListTree, view: () => <Categories /> },
      { code: "rules", title: "Reguli bancă", icon: Scale, view: () => <BankRules /> },
    ] }] : []),
    { group: "Valută", items: [
      { code: "rates", title: "Cursuri valutare", icon: TrendingUp, view: () => <Rates /> },
    ] },
  ];
}

/* Bani: conturile si casele, articolele, regulile bancii si cursurile, intr-o singura fereastra. */
export function MoneyHub({ tab, asked }) {
  const treasury = canSee(useRefs().me, "treasury");
  const groups = useMemo(() => moneySections(treasury), [treasury]);
  return <Hub title="Bani" icon={Wallet} groups={groups} tab={tab} asked={asked} label="Secțiunile ferestrei Bani" name="money" />;
}
