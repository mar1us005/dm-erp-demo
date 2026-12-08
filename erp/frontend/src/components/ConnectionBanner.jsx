import React, { useEffect, useRef, useState } from "react";
import { checkNow, isDown, subscribe } from "../lib/connection.js";

export const RECONNECTED = "dm-reconnected";

/**
 * Banda de sus cand serverul nu raspunde: DM verifica singur legatura, iar cand revine anunta ferestrele
 * (evenimentul „dm-reconnected”) sa-si reincarce datele. Ce e scris pe ecran nu se pierde.
 */
export function ConnectionBanner() {
  const [down, setDown] = useState(isDown());
  const [back, setBack] = useState(false);
  const timer = useRef(null);
  useEffect(() => subscribe((now) => {
    setDown(now);
    clearTimeout(timer.current);
    if (!now) {
      setBack(true);
      window.dispatchEvent(new Event(RECONNECTED));
      timer.current = setTimeout(() => setBack(false), 4000);
    } else {
      setBack(false);
    }
  }), []);
  useEffect(() => () => clearTimeout(timer.current), []);
  if (!down && !back) return null;
  return (
    <div className={down ? "connection-banner down" : "connection-banner back"} role="status" aria-live="polite">
      {down
        ? <>
            <span><strong>Fără legătură cu serverul.</strong> Ce ai scris rămâne aici; DM reîncearcă singur.</span>
            <button type="button" onClick={() => checkNow()}>Reîncearcă acum</button>
          </>
        : <span>Legătura a revenit. Datele se reîncarcă.</span>}
    </div>
  );
}
