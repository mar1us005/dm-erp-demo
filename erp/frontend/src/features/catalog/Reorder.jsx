import { vendorsFirst } from "../partners/clients.js";
import React, { useMemo, useState } from "react";
import { useRowList } from "../../components/RowList.jsx";
import { SortHeader } from "../../components/SortHeader.jsx";
import { useList } from "../../hooks/useList.js";
import { canCreate } from "../../layout/menus.js";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useSorted } from "../../lib/sort.js";
import { useRefs } from "../../state/refs.js";

const qty = (value) => Number(value ?? 0).toLocaleString("ro-MD", { maximumFractionDigits: 3 });

/** Randurile alese, grupate pe furnizor: fiecare furnizor primeste intrarea lui. Fara furnizor = un grup aparte. */
export function byVendor(rows, chosen, vendorOf) {
  const groups = new Map();
  for (const row of rows) {
    if (chosen[row.id] == null) continue;
    const vendor = vendorOf(row) || "";
    if (!groups.has(vendor)) groups.set(vendor, []);
    groups.get(vendor).push({ product: row.id, qty: chosen[row.id] });
  }
  return [...groups.entries()].map(([partner, items]) => ({ partner: partner ? Number(partner) : null, items }));
}

/* De comandat: produsele la care disponibilul a scazut sub stocul minim. Fiecare rand are furnizorul lui;
   la creare se face cate o intrare in ciorna pentru fiecare furnizor. */
export function Reorder() {
  const refs = useRefs();
  const { rows, error } = useList("/api/products/reorder/", refs.version);
  const [chosen, setChosen] = useState({});
  const [vendorFor, setVendorFor] = useState({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const vendors = useMemo(() => vendorsFirst(refs.partners, rows.map((row) => row.vendor)), [refs.partners, rows]);
  const table = useSorted(rows, "name", undefined, "reorder");
  const vendorOf = (row) => vendorFor[row.id] ?? (row.vendor ? String(row.vendor) : "");
  const groups = byVendor(rows, chosen, vendorOf);
  const toggle = (row) => setChosen((all) => {
    const next = { ...all };
    if (next[row.id] != null) delete next[row.id];
    else next[row.id] = String(Number(row.needed));
    return next;
  });
  const create = async () => {
    setBusy(true);
    setProblem("");
    try {
      for (const group of groups) {
        const doc = await request("/api/products/reorder/receipt/", { method: "POST", body: group });
        refs.openDocument("receipt", doc.id);
      }
      setChosen({});
    } catch (e) {
      setProblem(e.message);
    } finally {
      setBusy(false);
    }
  };
  const mayCreate = canCreate(refs.me, "receipt");
  const list = useRowList({
    rows: table.rows,
    title: "De comandat",
    open: (row) => refs.actions.productCard({ id: row.id, name: row.name }),
    extra: (row, group) => (mayCreate ? [{
      label: group.length > 1 ? `Alege ${group.length} produse` : chosen[row.id] != null ? "Scoate din comandă" : "Pune în comandă",
      onSelect: () => (group.length > 1
        ? setChosen((all) => ({ ...all, ...Object.fromEntries(group.map((item) => [item.id, all[item.id] ?? String(Number(item.needed))])) }))
        : toggle(row)),
    }] : []),
  });
  const picked = Object.keys(chosen).length;
  return (
    <section className="content full" onKeyDown={list.keys}>
      <div className="tools">
        {mayCreate && (
          <button type="button" className="primary" disabled={!picked || busy} onClick={create}>
            {busy ? "Se creează…" : groups.length > 1 ? `Creează ${groups.length} intrări (${picked} produse)` : `Creează intrare${picked ? ` (${picked})` : ""}`}
          </button>
        )}
      </div>
      {(error || problem) && <p className="error" role="alert">{error || problem}</p>}
      <div className="scroll fill row-list" {...list.area}>
        <table>
          <thead>
            <tr>
              {mayCreate && <th aria-label="Alege" />}
              <SortHeader name="code" sort={table.sort} onSort={table.toggle}>Cod</SortHeader>
              <SortHeader name="name" sort={table.sort} onSort={table.toggle}>Denumire</SortHeader>
              <SortHeader name="min_stock" sort={table.sort} onSort={table.toggle} className="num">Minim</SortHeader>
              <SortHeader name="available" sort={table.sort} onSort={table.toggle} className="num">Disponibil</SortHeader>
              <SortHeader name="needed" sort={table.sort} onSort={table.toggle} className="num">De comandat</SortHeader>
              <SortHeader name="vendor_name" sort={table.sort} onSort={table.toggle}>Furnizor</SortHeader>
              <SortHeader name="last_price" sort={table.sort} onSort={table.toggle} className="num">Ultimul preț</SortHeader>
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => (
              <tr key={row.id} {...list.row(row)}>
                {mayCreate && <td><input type="checkbox" aria-label={`Alege ${row.name}`} checked={chosen[row.id] != null} onChange={() => toggle(row)} /></td>}
                <td>{row.code}</td><td>{row.name}</td>
                <td className="num">{qty(row.min_stock)}</td><td className="num">{qty(row.available)}</td>
                <td className="num">
                  {chosen[row.id] != null
                    ? <input className="qty-input" type="number" min="0" step="any" aria-label={`Cantitate ${row.name}`} value={chosen[row.id]} onChange={(e) => setChosen({ ...chosen, [row.id]: e.target.value })} />
                    : qty(row.needed)}
                </td>
                <td>
                  {mayCreate ? (
                    <select aria-label={`Furnizorul pentru ${row.name}`} value={vendorOf(row)} onChange={(e) => setVendorFor({ ...vendorFor, [row.id]: e.target.value })}>
                      <option value="">—</option>
                      {vendors.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  ) : row.vendor_name || "—"}
                </td>
                <td className="num">{row.last_price == null ? "—" : money(row.last_price)}</td>
              </tr>
            ))}
            {!rows.length && <tr><td colSpan="8" className="muted">Nimic de comandat: toate produsele cu stoc minim sunt peste minim.</td></tr>}
          </tbody>
        </table>
      </div>
      <footer className="totals"><span>{rows.length} produse sub minim</span></footer>
      {list.menu}
    </section>
  );
}
