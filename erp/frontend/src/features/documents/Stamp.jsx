import React from "react";
import { STATUS } from "./status.js";

/* Elementul distinctiv: documentul inregistrat primeste o stampila. */
export function Stamp({ doc }) {
  if (!doc || doc.status === "draft") return <span className="draft-mark">Ciornă</span>;
  const word = doc.paid ? "Plătit" : STATUS[doc.status];
  const [year, month, day] = doc.date.split("-");
  return (
    <div className="stamp" key={word} role="status" aria-label={`Document ${word.toLowerCase()}`}>
      <strong>{word}</strong>
      <span>{doc.number}</span>
      <span>{day}.{month}.{year}</span>
    </div>
  );
}
