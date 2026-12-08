/* Regulile ecranului „Cursuri valutare”, fara interfata, ca sa poata fi testate. */
import { rateText } from "../reports/rates.js";

const MONTHS = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"];
const WEEK = ["du", "lu", "ma", "mi", "jo", "vi", "sâ"];
const WEEK_FULL = ["duminică", "luni", "marți", "miercuri", "joi", "vineri", "sâmbătă"];

export const thisMonth = () => new Date().toISOString().slice(0, 7);

/** Luna de dinainte (-1) sau de dupa (+1), ca „2026-11”. */
export function shiftMonth(month, step) {
  const [year, at] = month.split("-").map(Number);
  const next = new Date(Date.UTC(year, at - 1 + step, 1));
  return `${next.getUTCFullYear()}-${String(next.getUTCMonth() + 1).padStart(2, "0")}`;
}

export function monthTitle(month) {
  const [year, at] = month.split("-").map(Number);
  return `${MONTHS[at - 1]} ${year}`;
}

/** Ziua pentru lista din stanga si pentru titlul din dreapta. */
export function dayParts(date) {
  const [year, month, day] = date.split("-").map(Number);
  const week = new Date(Date.UTC(year, month - 1, day)).getUTCDay();
  return { day: String(day), week: WEEK[week], weekend: week === 0 || week === 6, full: `${WEEK_FULL[week]}, ${day} ${MONTHS[month - 1]} ${year}` };
}

/** Cursul unui diler intr-o zi: textul, tonul (report, carried, estimate) si explicatia de la trecerea cu mouse-ul. */
export function dealerCell(entry) {
  if (!entry?.rate) return { text: "—", tone: "none", title: "" };
  const value = rateText(entry.rate, 4);
  if (entry.source === "report") {
    const title = entry.count > 1
      ? `Din raportul dilerului: media a ${entry.count} operațiuni, între ${rateText(entry.low, 4)} și ${rateText(entry.high, 4)}`
      : "Din raportul dilerului: o operațiune";
    return { text: value, tone: "report", title };
  }
  if (entry.source === "carried") return { text: value, tone: "carried", title: "Zi fără operațiuni: rămâne ultimul curs din raport" };
  const bank = entry.source === "estimate" ? "cursul maib (vinde)" : "cursul BNM";
  return { text: `≈ ${value}`, tone: "estimate", title: `Estimare: ${bank}. Raportul dilerului pentru această zi încă n-a fost încărcat` };
}

/** Corectia de curs, cu semn: cu cat se schimba soldul in valuta cu dilerul. */
export function correctionText(value, currency) {
  if (value == null || value === "") return "—";
  const number = Number(value);
  const text = Math.abs(number).toLocaleString("ro-MD", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const sign = Math.abs(number) < 0.005 ? "" : number < 0 ? "−" : "+";
  return `${sign}${text} ${currency}`;
}

const SOURCES = { agent: "din raport", dealer: "cursul zilei", estimate: "estimat maib", bnm: "BNM" };
export const sourceLabel = (source) => SOURCES[source] ?? "";

/** Semnele zilei in lista din stanga: are operatiuni in raportul unui diler; cate semnale are. */
export function flags(day, signals = []) {
  const report = Object.values(day.rates).some((cell) => Object.values(cell.dealers ?? {}).some((entry) => entry.source === "report"));
  return { report, signals: signals.filter((signal) => signal.date === day.date).length };
}

/** Corectiile unei zile pe valute: [[valuta, suma]]. */
export function dayTotals(corrections) {
  return Object.entries(corrections ?? {}).filter(([key]) => key !== "count");
}
