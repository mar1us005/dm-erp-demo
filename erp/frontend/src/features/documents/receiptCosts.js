/* Cheltuielile pe intrare (transport, vama), ca „Дополнительные расходы на приобретение” din 1C. Stau in
   details.costs: [{kind, partner, amount, note}], in lei, fara TVA. */
export const COST_KINDS = [["transport", "Transport"], ["customs", "Vamă"], ["other", "Alte cheltuieli"]];

const cents = (value) => Math.round(value * 100) / 100;

export const costRows = (details) => (Array.isArray(details?.costs) ? details.costs : []);

export const costsTotal = (details) => cents(costRows(details).reduce((sum, row) => sum + (Number(row.amount) || 0), 0));

/** Impartirea pe randuri ca in 1C: dupa valoare, ultimul rand ia restul; fara valori, in parti egale. */
export function spread(total, weights) {
  if (!weights.length) return [];
  const whole = weights.reduce((sum, weight) => sum + weight, 0);
  const shares = whole ? weights : weights.map(() => 1);
  const base = whole || weights.length;
  let left = total;
  return shares.map((weight, index) => {
    const part = index === shares.length - 1 ? cents(left) : cents((total * weight) / base);
    left -= part;
    return part;
  });
}
