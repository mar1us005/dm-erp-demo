import { useEffect, useState } from "react";
import { request } from "../../lib/api.js";

/* Documentele de vanzare iau pretul din grila clientului. */
export const SELLING = ["offer", "proforma", "reservation", "invoice"];

/** Pret fixat pe grila, altfel Retail (pretul produsului) minus reducerea grilei. */
export function gridPrice(product, grid) {
  const fixed = grid?.prices?.[String(product.id)];
  if (fixed != null) return String(Number(fixed));
  const base = Number(product.sale_price || 0);
  const discount = grid && !grid.is_default ? Number(grid.discount || 0) : 0;
  return String(Math.round(base * (100 - discount)) / 100);
}

const LEI = ["", "MDL", "LEI", "LEU", "ЛЕЙ"];

/** Valuta in care e scris pretul produsului („USD”); gol pentru lei. In 1C codul valutei e un numar, iar
    denumirea e „USD” sau „Lei”, deci se cauta in ambele. */
export function priceCurrency(product, currencies) {
  const currency = (currencies ?? []).find((item) => item.id === product?.currency);
  if (!currency) return "";
  const names = [currency.code, currency.name].map((value) => String(value ?? "").trim().toUpperCase());
  if (names.some((name) => LEI.includes(name))) return "";
  return names.find((name) => /^[A-Z]{3}$/.test(name)) ?? "";
}

/** Pretul in lei la cursul zilei documentului (maib vinde; BNM cand lipseste). Fara curs pretul ramane cum e
    scris si `missing` spune ca trebuie trecut de mana. */
export function leiPrice(price, currency, rates) {
  if (!currency) return { price, rate: null };
  const rate = Number(rates?.[currency]);
  if (!rate) return { price, rate: null, missing: true };
  return { price: String(Math.round(Number(price) * rate * 100) / 100), rate };
}

export function useClientGrid(partner) {
  const [grid, setGrid] = useState(null);
  useEffect(() => {
    if (!partner) return undefined;
    let live = true;
    request(`/api/price-lists/for-partner/?partner=${partner}`).then((data) => live && setGrid(data)).catch(() => live && setGrid(null));
    return () => { live = false; };
  }, [partner]);
  return partner ? grid : null;
}

/** Se salveaza doar o schimbare reala: un pret nou, sau golirea unui pret fixat (revine la calcul). */
export function changed(value, shown, own, isDefault) {
  if (value === "") return !isDefault && own != null;
  return Number(value) !== Number(shown);
}

/** Adaosul fata de cost, in procente intregi; null cand lipseste costul sau pretul e in valuta (nu se compara cu lei). */
export function markup(price, cost, currency = "") {
  if (currency || cost == null || !Number(cost) || price == null || price === "") return null;
  return Math.round(((Number(price) - Number(cost)) / Number(cost)) * 100);
}
