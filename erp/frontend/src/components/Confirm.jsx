import React, { useEffect, useState } from "react";
import { Dialog } from "./Dialog.jsx";

/* Fereastra de confirmare comuna. Se cere din orice loc cu `await confirmAction({...})`; intoarce true sau false.
   Butonul ales implicit este „Anulează”, ca un Enter apasat din greseala sa nu faca nimic. */
let show = null;

export function confirmAction({ title, message = "", confirm = "Confirmă", cancel = "Anulează", danger = false }) {
  if (!show) return Promise.resolve(window.confirm([title, message].filter(Boolean).join("\n\n")));
  return new Promise((resolve) => show({ title, message, confirm, cancel, danger, resolve }));
}

/** Ruleaza `work` doar dupa confirmare. Pentru butoane: onClick={confirmed({...}, () => sterge(row))}. */
export function confirmed(options, work) {
  return async (...args) => {
    if (await confirmAction(typeof options === "function" ? options(...args) : options)) return work(...args);
    return undefined;
  };
}

export function ConfirmHost() {
  const [ask, setAsk] = useState(null);
  useEffect(() => {
    show = setAsk;
    return () => { show = null; };
  }, []);
  if (!ask) return null;
  const done = (value) => {
    setAsk(null);
    ask.resolve(value);
  };
  return (
    <Dialog
      title={ask.title}
      size="small confirm"
      onClose={() => done(false)}
      footer={(
        <>
          <button type="button" onClick={() => done(false)}>{ask.cancel}</button>
          <button type="button" className={ask.danger ? "danger" : "primary"} onClick={() => done(true)}>{ask.confirm}</button>
        </>
      )}
    >
      {ask.message && <p className="confirm-message">{ask.message}</p>}
    </Dialog>
  );
}
