import React, { useEffect, useRef, useState } from "react";
import { CalendarDays } from "lucide-react";
import { parseDay, shownDate } from "../lib/dateText.js";

/* Câmpul de dată al aplicației: arată zi.lună.an pe orice browser și primește data scrisă scurt (19.11, 191126).
   Se folosește ca <input type="date">: value este an-lună-zi, onChange primește un eveniment cu target.value.
   Butonul deschide calendarul browserului. */
export function DateInput({ value, onChange, disabled, required, min, max, className = "", ...rest }) {
  const [text, setText] = useState(shownDate(value));
  const [typing, setTyping] = useState(false);
  const picker = useRef(null);
  useEffect(() => { if (!typing) setText(shownDate(value)); }, [value, typing]);
  const send = (iso) => onChange?.({ target: { value: iso } });

  /* Întoarce true dacă data s-a schimbat. O dată greșită sau în afara limitelor readuce ce era. */
  const commit = () => {
    setTyping(false);
    if (!text.trim()) {
      if (!required && value) { send(""); return true; }
      setText(shownDate(value));
      return false;
    }
    const iso = parseDay(text);
    if (!iso || (min && iso < min) || (max && iso > max)) { setText(shownDate(value)); return false; }
    setText(shownDate(iso));
    if (iso === (value || "")) return false;
    send(iso);
    return true;
  };
  const open = () => {
    try { picker.current?.showPicker?.(); } catch { /* browser fără calendar: data se scrie de mână */ }
  };
  return (
    <span className={`date-field ${className}`.trim()}>
      <input
        {...rest} type="text" className="date-input" inputMode="numeric" autoComplete="off" placeholder="zz.ll.aaaa" maxLength={10}
        value={text} disabled={disabled} required={required}
        onChange={(event) => { setTyping(true); setText(event.target.value); }} onBlur={commit}
        // Primul Enter doar primește data scrisă; formularul pleacă la următorul, cu data deja pusă.
        onKeyDown={(event) => { if (event.key === "Enter" && typing && commit()) event.preventDefault(); }}
      />
      <button type="button" className="date-open" tabIndex={-1} aria-label="Alege din calendar" title="Alege din calendar" disabled={disabled} onClick={open}>
        <CalendarDays size={14} aria-hidden="true" />
      </button>
      <input
        ref={picker} type="date" className="date-native" tabIndex={-1} aria-hidden="true" value={value || ""} min={min} max={max} disabled={disabled}
        onChange={(event) => { if (event.target.value) { setTyping(false); send(event.target.value); } }}
      />
    </span>
  );
}
