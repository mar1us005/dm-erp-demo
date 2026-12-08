import React from "react";
import { markDown, reachable, untilUp } from "./connection.js";

const RELOADED = "dm-chunk-reload";

/** Bucata noua a programului nu s-a putut aduce: de obicei pentru ca pe server s-a instalat intre timp o versiune noua,
 *  iar fisierele vechi nu mai exista. Pagina se reincarca o singura data; a doua oara eroarea ramane vizibila. */
export function retryOnce(error, storage = window.sessionStorage, reload = () => window.location.reload()) {
  let tried = false;
  try {
    tried = storage.getItem(RELOADED) === "1";
    if (!tried) storage.setItem(RELOADED, "1");
  } catch {
    tried = true; // fara sessionStorage nu riscam reincarcari la nesfarsit
  }
  if (tried) throw error;
  reload();
  return new Promise(() => {}); // pagina pleaca; nimic de aratat pana atunci
}

/** Aduce bucata; daca serverul nu raspunde, asteapta legatura (cu banda „Fără legătură”) si incearca din nou. Doar
 *  cand serverul raspunde si bucata tot lipseste (versiune noua instalata), pagina se reincarca o data. */
export async function loadWithNetwork(load, net = { reachable, markDown, untilUp }) {
  try {
    return await load();
  } catch (error) {
    if (await net.reachable()) return retryOnce(error);
    net.markDown();
    await net.untilUp();
    try {
      return await load();
    } catch (again) {
      return retryOnce(again);
    }
  }
}

/** O componenta exportata cu nume, adusa abia cand e nevoie de ea. */
export function lazyNamed(load, name) {
  return React.lazy(() =>
    loadWithNetwork(load).then((module) => {
      try {
        window.sessionStorage.removeItem(RELOADED);
      } catch {
        /* nimic de curatat */
      }
      return { default: module[name] };
    }),
  );
}
