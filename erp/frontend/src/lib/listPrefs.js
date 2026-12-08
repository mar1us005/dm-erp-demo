import { useCallback, useState } from "react";
import { request } from "./api.js";

/* Sortarea si filtrele alese in liste: stau pe cont, ca bara rapida, si il urmeaza pe om pe orice calculator. */

let store = {};
let timer = null;

/** Doar liste cu alegeri in forma de obiect; restul se arunca. */
export function cleanLists(data) {
  return Object.fromEntries(Object.entries(data && typeof data === "object" ? data : {})
    .filter(([, value]) => value && typeof value === "object" && !Array.isArray(value)));
}

export function loadListPrefs(saved) {
  store = cleanLists(saved);
}

export function listPref(list, field, fallback) {
  return store[list]?.[field] ?? fallback;
}

const upload = (lists) => {
  clearTimeout(timer);
  timer = setTimeout(() => {
    request("/api/me/desk/", { method: "PUT", body: { lists } }).catch(() => { /* ramane pana la inchiderea paginii */ });
  }, 800);
};

export function setListPref(list, field, value, send = upload) {
  store = { ...store, [list]: { ...store[list], [field]: value } };
  send(store);
}

/** O alegere a listei (filtru, comutator) tinuta minte pe cont. */
export function useRemembered(list, field, initial) {
  const [value, setValue] = useState(() => listPref(list, field, initial));
  const change = useCallback((next) => {
    setValue(next);
    setListPref(list, field, next);
  }, [list, field]);
  return [value, change];
}
