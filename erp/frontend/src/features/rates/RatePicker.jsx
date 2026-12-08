import React from "react";
import { useList } from "../../hooks/useList.js";
import { MANUAL, rateLabel, rateOf, rateOptions } from "./rateTypes.js";

/** Tipurile de curs si cursurile lor in ziua data; null pana vin de la server. */
export function useRateDay(date, wanted = true) {
  const { rows } = useList(wanted && date ? `/api/rate-types/day/?date=${date}` : null);
  return rows?.types && rows.date === date ? rows : null;
}

/**
 * Alegerea cursului, aceeasi pe orice document cu valuta: „Tip curs” (cu cursul zilei langa fiecare tip) si „Curs”.
 * Cursul se scrie doar la tipul „Scris de mână”; la celelalte se ia singur din ziua documentului.
 * onChange primeste { rate_type, rate }: rate este textul scris de mana, gol la celelalte tipuri.
 */
export function RatePicker({ table, currency, type, rate, onChange, disabled, compact = false }) {
  const options = rateOptions(table, currency, type);
  const manual = type === MANUAL;
  const shown = manual ? rate ?? "" : rateOf(table, type, currency) ?? "";
  const missing = !manual && table && rateOf(table, type, currency) == null;
  const pick = (key) => onChange({ rate_type: key, rate: key === MANUAL ? String(shown || "") : "" });
  return (
    <>
      <label>Tip curs
        <select aria-label="Tip curs" value={type} onChange={(e) => pick(e.target.value)} disabled={disabled || !table}>
          {!table && <option value={type}>se încarcă…</option>}
          {options.map((row) => <option key={row.key} value={row.key} disabled={row.missing && row.key !== type}>{rateLabel(row)}</option>)}
        </select>
      </label>
      <label>{compact ? "Curs" : `Curs, lei pentru 1 ${currency}`}
        <input
          aria-label="Curs" type="number" min="0" step="0.0001" value={shown} disabled={disabled || !manual}
          aria-invalid={missing || undefined} placeholder={manual ? "scrie cursul" : "fără curs"}
          title={manual ? "Curs scris de mână" : missing ? "Tipul ales nu are curs în ziua documentului: alege altul sau „Scris de mână”" : "Se ia singur din ziua documentului"}
          onChange={(e) => onChange({ rate_type: MANUAL, rate: e.target.value })}
        />
      </label>
    </>
  );
}
