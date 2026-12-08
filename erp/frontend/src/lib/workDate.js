import { today } from "./format.js";

const KEY = "erp-work-date";
const DAY = /^\d{4}-\d{2}-\d{2}$/;

/* Data de lucru: ziua pe care o primesc documentele noi. Tine doar cat sesiunea, ca sa nu ramana uitata pe alta zi. */
export function workDate(store = sessionStorage, now = today()) {
  const saved = store.getItem(KEY);
  return saved && DAY.test(saved) ? saved : now;
}

/** Alege data de lucru; ziua de azi (sau nimic) inseamna „fara data aleasa”. */
export function setWorkDate(day, store = sessionStorage, now = today()) {
  if (!day || day === now || !DAY.test(day)) store.removeItem(KEY);
  else store.setItem(KEY, day);
  return workDate(store, now);
}

export const clearWorkDate = (store = sessionStorage) => store.removeItem(KEY);

export const shownDay = (day) => day.split("-").reverse().join(".");
