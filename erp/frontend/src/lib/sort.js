import { useMemo, useState } from "react";
import { listPref, setListPref } from "./listPrefs.js";

/** Compara doua valori ca un om: numerele ca numere, textul in ordinea alfabetului romanesc, golurile la coada. */
export function compareValues(a, b) {
  const empty = (value) => value === null || value === undefined || value === "";
  if (empty(a) || empty(b)) return empty(a) === empty(b) ? 0 : empty(a) ? 1 : -1;
  const x = Number(a);
  const y = Number(b);
  if (Number.isFinite(x) && Number.isFinite(y) && String(a).trim() !== "" && String(b).trim() !== "") return x - y;
  return String(a).localeCompare(String(b), "ro", { numeric: true, sensitivity: "base" });
}

/** Randurile sortate dupa coloana aleasa; `pick` scoate valoarea coloanei din rand. */
export function sortRows(rows, key, direction, pick = (row, name) => row[name]) {
  if (!key) return rows;
  const sign = direction === "desc" ? -1 : 1;
  const empty = (value) => value === null || value === undefined || value === "";
  // Randurile fara valoare stau la coada in ambele directii: nu ele sunt cele cautate.
  return [...rows].sort((a, b) => {
    const x = pick(a, key);
    const y = pick(b, key);
    if (empty(x) || empty(y)) return empty(x) === empty(y) ? 0 : empty(x) ? 1 : -1;
    return sign * compareValues(x, y);
  });
}

/** Clic pe aceeasi coloana schimba directia; clic pe alta incepe crescator. */
export const nextSort = (current, key) => (current.key === key ? { key, direction: current.direction === "asc" ? "desc" : "asc" } : { key, direction: "asc" });

/** `list` e numele listei: cu el, sortarea aleasa se tine minte pe cont. */
export function useSorted(rows, initial = "", pick, list = "") {
  const [sort, setSort] = useState(() => (list && listPref(list, "sort", null)) || { key: initial, direction: "asc" });
  const sorted = useMemo(() => sortRows(rows, sort.key, sort.direction, pick), [rows, sort, pick]);
  const toggle = (key) => {
    const next = nextSort(sort, key);
    setSort(next);
    if (list) setListPref(list, "sort", next);
  };
  return { rows: sorted, sort, toggle };
}
