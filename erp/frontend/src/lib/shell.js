/**
 * Ce ecran se deschide după conectare: „loading” cât nu se știe cine e utilizatorul, „scan” pentru depozitar sau
 * pentru adresa terminată în #scan (cui are voie), altfel „work”, aplicația întreagă.
 * Spațiul de lucru nu se deschide înainte de a ști rolul: el încarcă nomenclatorul și agenții, iar depozitarul nu
 * are nevoie de ele (pe scaner, prin Wi-Fi, asta însemna câteva secunde de așteptare și un salt de ecran).
 */
export function shellFor(me, scanner) {
  if (!me) return "loading";
  if (me.role === "storekeeper" || (scanner && me.scans)) return "scan";
  return "work";
}
