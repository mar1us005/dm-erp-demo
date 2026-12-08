/* Data pe ecran este mereu zi.lună.an. Câmpul de dată al browserului o arată după limba lui (11/19/2026 în engleză),
   de aceea data se scrie și se citește aici. */

export const shownDate = (iso) => (iso ? String(iso).slice(0, 10).split("-").reverse().join(".") : "");
/** Aceeasi data, cu „—” cand lipseste (in tabele si fise, unde o casuta goala ar parea o greseala). */
export const dayOrDash = (iso) => shownDate(iso) || "—";

/** Data scrisă de om, ca an-lună-zi; gol dacă nu e o zi adevărată. Fără an se ia anul dat (cel curent). */
export function parseDay(text, year = new Date().getFullYear()) {
  const clean = String(text ?? "").trim();
  if (!clean) return "";
  let parts = clean.split(/[.,/\-\s]+/).filter(Boolean);
  if (parts.length === 1 && /^\d+$/.test(clean)) {
    if (clean.length === 8) parts = [clean.slice(0, 2), clean.slice(2, 4), clean.slice(4)];
    else if (clean.length === 6) parts = [clean.slice(0, 2), clean.slice(2, 4), clean.slice(4)];
    else if (clean.length === 4) parts = [clean.slice(0, 2), clean.slice(2)];
  }
  if (parts.length < 2 || parts.length > 3 || parts.some((part) => !/^\d+$/.test(part))) return "";
  const [day, month] = parts.map(Number);
  let full = parts.length === 3 ? Number(parts[2]) : year;
  if (parts.length === 3 && parts[2].length <= 2) full += 2000;
  const made = new Date(Date.UTC(full, month - 1, day));
  if (full < 1990 || full > 2100 || made.getUTCFullYear() !== full || made.getUTCMonth() !== month - 1 || made.getUTCDate() !== day) return "";
  return `${full}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}
