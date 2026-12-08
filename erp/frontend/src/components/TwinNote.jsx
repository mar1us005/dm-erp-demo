import React from "react";

/* Avertizarea de dublură de sub denumire: nu oprește salvarea, doar arată că aceeași denumire există deja. */
export function TwinNote({ rows, what }) {
  if (!rows.length) return null;
  return (
    <p className="notice wide twin-note" role="status">
      Există deja {what} cu această denumire: {rows.map((row) => `${row.code ? `${row.code} · ` : ""}${row.name}${row.fiscal_code ? ` (${row.fiscal_code})` : ""}`).join("; ")}.
      {" "}Verifică să nu fie o dublură.
    </p>
  );
}
