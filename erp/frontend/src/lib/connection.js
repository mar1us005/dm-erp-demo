/* Legatura cu serverul. Cand o cerere nu ajunge (retea cazuta, server in repornire), DM nu ramane pe ecran alb:
   arata banda „Fără legătură”, verifica singur din cateva in cateva secunde si, cand serverul raspunde din nou,
   anunta ferestrele sa-si reincarce datele. Ce e scris si nesalvat ramane pe ecran. */

const listeners = new Set();
let down = false;
let timer = null;
let attempt = 0;
let waiting = [];

// Fisierul cel mai mic servit de DM; cerut fara cache, raspunsul lui spune ca serverul e acolo.
const PROBE = "/static/dm.svg";
// Pauzele intre verificari: repede la inceput, apoi tot mai rar, cel mult 15 secunde.
export const DELAYS = [2000, 3000, 5000, 8000, 15000];

export const delayFor = (step) => DELAYS[Math.min(step, DELAYS.length - 1)];

/** Raspunsurile care inseamna „serverul nu e acolo acum”, nu „cererea e gresita”. */
export const unreachableStatus = (status) => status === 502 || status === 503 || status === 504;

export const isDown = () => down;

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function announce() {
  for (const listener of [...listeners]) listener(down);
}

export async function reachable(fetcher = fetch) {
  try {
    const response = await fetcher(`${PROBE}?t=${Date.now()}`, { method: "HEAD", cache: "no-store" });
    return response.ok || response.status === 304;
  } catch {
    return false;
  }
}

function schedule() {
  clearTimeout(timer);
  timer = setTimeout(async () => {
    if (await reachable()) markUp();
    else {
      attempt += 1;
      schedule();
    }
  }, delayFor(attempt));
}

export function markDown() {
  if (down) return;
  down = true;
  attempt = 0;
  announce();
  schedule();
}

export function markUp() {
  if (!down) return;
  down = false;
  clearTimeout(timer);
  const ready = waiting;
  waiting = [];
  for (const resolve of ready) resolve();
  announce();
}

/** Asteapta pana raspunde serverul; daca e deja acolo, se intoarce imediat. */
export function untilUp() {
  if (!down) return Promise.resolve();
  return new Promise((resolve) => waiting.push(resolve));
}

/** Verifica acum, fara sa astepte pauza (butonul „Reîncearcă acum”, revenirea retelei in Windows). */
export async function checkNow() {
  if (await reachable()) markUp();
  else if (down) schedule();
}

if (typeof window !== "undefined") {
  window.addEventListener("offline", markDown);
  window.addEventListener("online", () => { checkNow(); });
}
