import React, { useEffect, useRef, useState } from "react";

/* Celula de preț din grilă. Își ține singură textul, așa că salvarea unui alt preț nu o reface și nu-i ia cursorul.
   Enter și săgeata jos trec la același preț de pe rândul următor, săgeata sus pe cel dinainte; Esc readuce ce era. */
export function PriceCell({ value, label, className = "", title, onCommit }) {
  const shown = String(Number(value));
  const [text, setText] = useState(shown);
  const box = useRef(null);
  // Prețul vine schimbat din afară (alt preț salvat, altă reducere): se arată, dar nu peste ce scrie omul acum.
  useEffect(() => {
    if (document.activeElement !== box.current) setText(shown);
  }, [shown]);

  const commit = () => {
    if (text !== shown) onCommit(text);
  };
  const move = (event, step) => {
    const cell = event.currentTarget.closest("td");
    const row = cell?.parentElement;
    const at = row ? [...row.children].indexOf(cell) : -1;
    const target = (step > 0 ? row?.nextElementSibling : row?.previousElementSibling)?.children[at]?.querySelector("input");
    event.preventDefault();
    event.stopPropagation();
    if (target) { target.focus(); target.select(); } else event.currentTarget.blur();
  };
  const keys = (event) => {
    if (event.key === "Enter" || event.key === "ArrowDown") move(event, 1);
    else if (event.key === "ArrowUp") move(event, -1);
    else if (event.key === "Escape" && text !== shown) { event.stopPropagation(); setText(shown); }
  };
  return (
    <input
      ref={box} aria-label={label} className={className} type="number" min="0" step="0.01" value={text} title={title}
      onChange={(event) => setText(event.target.value)} onFocus={(event) => event.target.select()} onBlur={commit} onKeyDown={keys}
      // Rotița mouse-ului nu schimbă prețul din greșeală.
      onWheel={(event) => event.currentTarget.blur()}
    />
  );
}
