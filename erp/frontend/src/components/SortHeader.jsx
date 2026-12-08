import React from "react";

/** Antet de coloana pe care se poate da clic ca sa sorteze. */
export function SortHeader({ name, sort, onSort, className = "", children }) {
  const active = sort.key === name;
  return (
    <th className={`sortable ${className}`.trim()} aria-sort={active ? (sort.direction === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={() => onSort(name)}>
        {children}<span className="sort-mark" aria-hidden="true">{active ? (sort.direction === "asc" ? "↑" : "↓") : ""}</span>
      </button>
    </th>
  );
}
