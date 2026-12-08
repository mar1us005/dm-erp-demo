import { remembered } from "../../lib/display.js";
import { useEffect, useRef } from "react";
import { request } from "../../lib/api.js";
import { photoSize, wantsScanFocus } from "./countRules.js";

export const when = (value) => (value ? new Date(value).toLocaleString("ro-MD", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "");

/* Semnal scurt la fiecare scanare: un ton pentru „in regula”, doua joase pentru „problema”. Asa nu te uiti la ecran. */
export function signal(ok) {
  try {
    // „Sunet la scanare” din Setari afisare: oprit inseamna fara sunet si fara vibratie.
    if (remembered().scansound === "off") return;
    navigator.vibrate?.(ok ? 40 : [70, 60, 70]);
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) return;
    const context = signal.context ?? (signal.context = new Audio());
    const tone = (frequency, start, length) => {
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.frequency.value = frequency;
      gain.gain.value = 0.12;
      oscillator.connect(gain).connect(context.destination);
      oscillator.start(context.currentTime + start);
      oscillator.stop(context.currentTime + start + length);
    };
    if (ok) tone(1100, 0, 0.09);
    else { tone(260, 0, 0.16); tone(220, 0.2, 0.2); }
  } catch { /* fara sunet aplicatia merge la fel */ }
}

/* Fotografia se micsoreaza pe aparat, ca sa plece repede si prin VPN. */
export function shrink(file) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => {
      const size = photoSize(image.naturalWidth, image.naturalHeight);
      const canvas = document.createElement("canvas");
      canvas.width = size.width;
      canvas.height = size.height;
      canvas.getContext("2d").drawImage(image, 0, 0, size.width, size.height);
      URL.revokeObjectURL(image.src);
      resolve(canvas.toDataURL("image/jpeg", 0.82).split(",")[1]);
    };
    image.onerror = () => reject(new Error("Fotografia nu poate fi citită."));
    image.src = URL.createObjectURL(file);
  });
}

/**
 * Scanerul lucreaza ca tastatura: orice scanare facuta cand nu e activ niciun camp ajunge in campul `box`.
 * `root` este ecranul numaratorii: tastele apasate in alta fereastra a aplicatiei nu se ating.
 */
export function useScanFocus(box, root, enabled = true) {
  useEffect(() => {
    if (!enabled) return undefined;
    const onKey = (event) => {
      const active = document.activeElement;
      const outside = active && active !== document.body && !root.current?.contains(active);
      if (outside || document.querySelector("[role=dialog], dialog[open]")) return;
      if (box.current && active !== box.current && wantsScanFocus(event, active)) box.current.focus();
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [box, root, enabled]);
}

/**
 * Progresul in timp real: la cateva secunde intreaba serverul doar daca s-a schimbat ceva in numaratoare si cheama
 * `onChange` cand da. Cat fereastra nu e la vedere nu intreaba nimic.
 */
export function useLive(sessionId, known, onChange, every = 2500) {
  const state = useRef({ known, onChange });
  state.current = { known, onChange };
  useEffect(() => {
    if (!sessionId) return undefined;
    let busy = false;
    const tick = async () => {
      if (busy || document.hidden) return;
      busy = true;
      try {
        const { stamp } = await request(`/api/counts/${sessionId}/stamp/`);
        if (stamp !== state.current.known) state.current.onChange(stamp);
      } catch { /* fara legatura: se incearca din nou la urmatoarea bataie */ }
      busy = false;
    };
    const timer = setInterval(tick, every);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", tick); };
  }, [sessionId, every]);
}
