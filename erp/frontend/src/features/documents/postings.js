/* Inregistrarile citite din 1C vin cate una pe rand de document; aici se aduna pe perechea debit / credit. */
export function groupEntries(rows) {
  const found = new Map();
  for (const row of rows ?? []) {
    const key = `${row.debit}/${row.credit}`;
    const slot = found.get(key) ?? { debit: row.debit, credit: row.credit, amount: 0, qty: 0 };
    slot.amount = Math.round((slot.amount + Number(row.amount || 0)) * 100) / 100;
    slot.qty = Math.round((slot.qty + Number(row.qty || 0)) * 1000) / 1000;
    found.set(key, slot);
  }
  return [...found.values()];
}
