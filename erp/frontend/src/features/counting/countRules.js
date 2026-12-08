/* Regulile ecranului de numarare, fara interfata. */

/** Progresul unei numaratori, pe scurt: „12 din 40 produse · 318 serii”. */
export function progressText(session) {
  const products = Number(session?.products) || 0;
  const done = Number(session?.done) || 0;
  const serials = Number(session?.serials) || 0;
  if (!products) return "nimic numărat încă";
  return `${done} din ${products} ${products === 1 ? "produs finalizat" : "produse finalizate"} · ${serials} ${serials === 1 ? "serie" : "serii"}`;
}

/** Dimensiunile la care se micsoreaza o fotografie inainte de trimitere: latura mare cel mult `limit`. */
export function photoSize(width, height, limit = 1600) {
  const longest = Math.max(width, height);
  if (!longest || longest <= limit) return { width, height };
  const scale = limit / longest;
  return { width: Math.round(width * scale), height: Math.round(height * scale) };
}

/** Cantitatea aratata langa produs: seriile se numara, restul are unitate. */
export function countedText(row) {
  const qty = Number(row?.qty) || 0;
  if (row?.tracks_serials) return `${qty} ${qty === 1 ? "serie" : "serii"}`;
  return `${qty.toLocaleString("ro-MD", { maximumFractionDigits: 3 })} ${row?.unit || ""}`.trim();
}

/** Produsele numarate, cele in lucru primele. */
export function byProgress(rows) {
  return [...rows].sort((a, b) => (a.status === b.status ? a.name.localeCompare(b.name, "ro") : a.status === "counting" ? -1 : 1));
}

/** Cat s-a numarat dintr-o grupa a nomenclatorului: „3 din 40 numărate”. */
export function groupText(group) {
  const products = Number(group?.products) || 0;
  const counted = Number(group?.counted) || 0;
  if (!products) return "fără produse";
  if (!counted) return `${products} ${products === 1 ? "produs" : "produse"}`;
  return `${counted} din ${products} numărate`;
}

/**
 * Scanerul scrie ca o tastatura. Cand nu e activ niciun camp (ai atins un buton, o lista), prima litera a scanarii
 * muta scrisul in campul de scanare, ca sa nu se piarda. Ce se scrie intr-un camp ramane acolo.
 */
export function wantsScanFocus(event, active) {
  if (event.ctrlKey || event.altKey || event.metaKey) return false;
  const key = event.key ?? "";
  if (key.length !== 1 && key !== "Unidentified") return false;
  if (!active) return true;
  return !["INPUT", "TEXTAREA", "SELECT"].includes(active.tagName) && !active.isContentEditable;
}
