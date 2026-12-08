/* O fereastra cu modificari nesalvate spune aici ca vrea sa fie intrebata inainte de inchidere. */
const guards = new Map();

export function setGuard(key, ask) {
  guards.set(key, ask);
  return () => { if (guards.get(key) === ask) guards.delete(key); };
}

/** Se poate inchide fereastra? Fara paznic, da. */
export async function canClose(key) {
  const ask = guards.get(key);
  return ask ? Boolean(await ask()) : true;
}
