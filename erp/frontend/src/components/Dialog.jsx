import React, { useEffect, useRef } from "react";
import { confirmAction } from "./Confirm.jsx";

/**
 * Fereastra peste lista. Esc inchide (cu intrebare daca sunt modificari nesalvate).
 * Formularul din interior se trimite cu Enter, ca orice formular.
 */
export function Dialog({ title, subtitle, onClose, dirty = false, children, footer, size = "" }) {
  const ref = useRef(null);
  const close = () => {
    if (!dirty) {
      onClose();
      return;
    }
    confirmAction({
      title: "Închizi fără să salvezi?", message: "Ai modificări nesalvate în această fereastră. Se pierd dacă o închizi acum.",
      confirm: "Închide fără salvare", cancel: "Înapoi la editare", danger: true,
    }).then((ok) => ok && onClose());
  };
  const closeRef = useRef(close);
  closeRef.current = close;

  useEffect(() => {
    const previous = document.activeElement;
    // In ordinea preferintei, nu a paginii: altfel butonul de inchidere din antet ar lua focusul.
    const first = ["[data-autofocus]", ".dialog-body input:not([disabled]), .dialog-body select:not([disabled])", "footer button:first-child"]
      .map((selector) => ref.current.querySelector(selector))
      .find(Boolean);
    first?.focus();
    first?.select?.();
    const key = (event) => {
      // Cu doua ferestre deschise (de exemplu o confirmare peste formular) raspunde doar cea de deasupra.
      const open = document.querySelectorAll(".dialog");
      if (open[open.length - 1] !== ref.current) return;
      if (event.key === "Escape") { event.stopPropagation(); closeRef.current(); }
      if (event.key === "Tab") {
        const focusable = [...ref.current.querySelectorAll("input, select, textarea, button, [tabindex='0']")].filter((el) => !el.disabled);
        const [head, tail] = [focusable[0], focusable.at(-1)];
        if (event.shiftKey && document.activeElement === head) { event.preventDefault(); tail.focus(); }
        if (!event.shiftKey && document.activeElement === tail) { event.preventDefault(); head.focus(); }
      }
    };
    document.addEventListener("keydown", key, true);
    return () => { document.removeEventListener("keydown", key, true); previous?.focus?.(); };
  }, []);

  return (
    <div className="dialog-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) close(); }}>
      <section ref={ref} className={`dialog ${size}`} role="dialog" aria-modal="true" aria-labelledby="dialog-title">
        <header>
          <div>
            <h2 id="dialog-title">{title}</h2>
            {subtitle && <p className="muted">{subtitle}</p>}
          </div>
          <button type="button" className="close" aria-label="Închide" onClick={close}>×</button>
        </header>
        <div className="dialog-body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </section>
    </div>
  );
}
