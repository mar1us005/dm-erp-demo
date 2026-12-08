export const today = () => new Date().toISOString().slice(0, 10);

let grouping = "dot";

/** Cum se despart miile pe ecran: cu punct (1.234,50) sau cu spatiu (1 234,50). Documentele tiparite nu se schimba. */
export const setGrouping = (value) => { grouping = value === "space" ? "space" : "dot"; };

export const money = (value) => {
  const text = Number(value || 0).toLocaleString("ro-MD", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return grouping === "space" ? text.replace(/\./g, "\u00a0") : text;
};

/* Regulile seriilor, aceleasi peste tot: fara spatii, cu litere mari. */
export const cleanSerial = (value) => String(value ?? "").replace(/\s+/g, "").toUpperCase();
/* Aceeasi forma: aceeasi lungime si semnele (liniuta, punct, bara) in aceleasi locuri; literele si cifrele se pot amesteca. */
const serialShape = (value) => cleanSerial(value).replace(/[\p{L}\p{N}]/gu, "x");
export const sameStyle = (first, number) => serialShape(first) === serialShape(number);
export const parseSerials =(text) => text.split(/[\s,;]+/).filter(Boolean).map(cleanSerial);

export function quarter() {
  const now = new Date();
  const start = Math.floor(now.getMonth() / 3) * 3;
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  return [iso(new Date(now.getFullYear(), start, 1)), iso(new Date(now.getFullYear(), start + 3, 0))];
}

