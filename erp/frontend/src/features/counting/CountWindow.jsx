import React, { useEffect, useRef, useState } from "react";
import { useRefs } from "../../state/refs.js";
import { CountApp } from "./CountApp.jsx";

const WIDE = 900;

/* Numaratoarea deschisa ca fereastra in aplicatia intreaga, pentru administrator si operator. Cand fereastra e lata,
   nomenclatorul si produsul deschis stau alaturi; progresul celor care scaneaza apare singur. */
export function CountWindow() {
  const refs = useRefs();
  const box = useRef(null);
  const [wide, setWide] = useState(false);
  useEffect(() => {
    const measure = () => setWide((box.current?.clientWidth ?? 0) >= WIDE);
    measure();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);
  return (
    <div className="count-window" ref={box}>
      <CountApp me={refs.me} onOpenDocument={refs.openDocument} wide={wide} />
      {!wide && <p className="muted count-hint">Pe scaner deschide aceeași adresă terminată în <b>#scan</b>: ecranul rămâne doar cu numărarea.</p>}
    </div>
  );
}
