import React from "react";

/* Semnul DM: D este o jumatate de disc, m sunt doua arcade; a doua, violet, merge inainte.
   Aceleasi forme rotunjite ca butoanele si cardurile aplicatiei. */
export function Logo({ size = 36, light = false, className = "" }) {
  // Fara „light”, literele urmeaza culoarea textului din tema (si in tema intunecata).
  const ink = light ? "#ffffff" : "var(--ink)";
  return (
    <svg className={`logo ${className}`} width={size} height={size} viewBox="0 0 64 64" role="img" aria-label="DM">
      <path className="logo-d" d="M6 14H13A18 18 0 0 1 13 50H6Z" style={{ fill: ink }} />
      <path className="logo-m1" d="M34 50V22A6.5 6.5 0 0 1 46 22V50" fill="none" style={{ stroke: ink }} strokeWidth="7" />
      <path className="logo-m2" d="M46 50V22A6.5 6.5 0 0 1 58 22V50" fill="none" style={{ stroke: light ? "#8c70ff" : "var(--violet)" }} strokeWidth="7" />
    </svg>
  );
}
