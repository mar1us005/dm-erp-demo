import React, { useState } from "react";
import { confirmAction } from "../../components/Confirm.jsx";
import { Dialog } from "../../components/Dialog.jsx";
import { useRowList } from "../../components/RowList.jsx";
import { request } from "../../lib/api.js";
import { when } from "../../lib/device.js";
import { useList } from "../../hooks/useList.js";

/** Ordinea grilelor dupa o mutare: Retail ramane prima, celelalte primesc 1, 2, 3… */
export function reordered(grids, index, step) {
  const others = grids.filter((g) => !g.is_default);
  const to = index + step;
  if (to < 0 || to >= others.length) return [];
  const next = [...others];
  [next[index], next[to]] = [next[to], next[index]];
  return next.map((grid, at) => ({ id: grid.id, order: at + 1 })).filter((row, at) => row.order !== others[at].order || next[at].id !== others[at].id);
}

/* Grilele de pret: Retail plus cele pe care le alegi pentru agenti (Dealer, B2B…). */
export function PriceGrids({ grids, onClose, onChanged }) {
  const [rows, setRows] = useState(() => grids.map((g) => ({ ...g, discount: String(Number(g.discount)) })));
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const run = async (work) => {
    try {
      setError("");
      await work();
      onChanged();
    } catch (e) {
      setError(e.message);
    }
  };
  const others = rows.filter((g) => !g.is_default);
  const save = (grid, body) => run(async () => {
    const saved = await request(`/api/price-lists/${grid.id}/`, { method: "PATCH", body });
    setRows((list) => list.map((g) => (g.id === grid.id ? { ...g, ...saved, discount: String(Number(saved.discount)) } : g)));
  });
  const move = (index, step) => run(async () => {
    const changes = reordered(rows, index, step);
    for (const change of changes) await request(`/api/price-lists/${change.id}/`, { method: "PATCH", body: { order: change.order } });
    setRows((list) => [...list].map((g) => ({ ...g, order: changes.find((c) => c.id === g.id)?.order ?? g.order })).sort((a, b) => Number(b.is_default) - Number(a.is_default) || a.order - b.order));
  });
  const add = (event) => {
    event.preventDefault();
    run(async () => {
      const saved = await request("/api/price-lists/", { method: "POST", body: { name: name.trim(), discount: "0", order: others.length + 1 } });
      setRows((list) => [...list, { ...saved, discount: String(Number(saved.discount)) }]);
      setName("");
    });
  };
  const remove = async (grid) => {
    const used = grid.partners ? ` ${grid.partners} ${grid.partners === 1 ? "agent trece" : "agenți trec"} pe Retail.` : "";
    if (!(await confirmAction({ title: `Ștergi grila ${grid.name}?`, message: `Se șterg și prețurile fixate pe ea.${used}`, confirm: "Șterge", danger: true }))) return;
    run(async () => {
      await request(`/api/price-lists/${grid.id}/`, { method: "DELETE" });
      setRows((list) => list.filter((g) => g.id !== grid.id));
    });
  };
  const place = (grid) => others.findIndex((g) => g.id === grid.id);
  const list = useRowList({
    rows,
    remove: ([grid]) => remove(grid),
    canRemove: (grid) => !grid.is_default,
    extra: (grid, group) => (group.length > 1 || grid.is_default ? [] : [
      { label: "Mută mai sus", disabled: place(grid) === 0, onSelect: () => move(place(grid), -1) },
      { label: "Mută mai jos", disabled: place(grid) === others.length - 1, onSelect: () => move(place(grid), 1) },
    ]),
  });
  return (
    <Dialog title="Grile de preț" onClose={onClose} footer={<button type="button" className="primary" onClick={onClose}>Gata</button>}>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row-list" {...list.area}>
      <table className="grid-list">
        <thead><tr><th>Grila</th><th className="num">Reducere, %</th><th className="num">Agenți</th><th className="more-cell" /></tr></thead>
        <tbody>
          {rows.map((grid) => {
            return (
              <tr key={grid.id} {...list.row(grid)}>
                <td>
                  {grid.is_default ? <b>{grid.name}</b> : (
                    <input aria-label={`Denumirea grilei ${grid.name}`} defaultValue={grid.name} maxLength={60}
                      onBlur={(e) => e.target.value.trim() && e.target.value.trim() !== grid.name && save(grid, { name: e.target.value.trim() })}
                      onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
                  )}
                </td>
                <td className="num">
                  {grid.is_default ? "—" : (
                    <input aria-label={`Reducerea grilei ${grid.name}`} type="number" min="0" max="100" step="0.5" defaultValue={grid.discount}
                      onBlur={(e) => Number(e.target.value) !== Number(grid.discount) && save(grid, { discount: e.target.value || "0" })}
                      onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
                  )}
                </td>
                <td className="num">{grid.partners || "—"}</td>
                {grid.is_default ? <td className="more-cell" /> : list.more(grid, grid.name)}
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
      {list.menu}
      <form className="row-form" onSubmit={add}>
        <label>Grilă nouă<input placeholder="Dealer" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} /></label>
        <button className="primary" disabled={!name.trim()}>Adaugă</button>
      </form>
    </Dialog>
  );
}

/* Istoricul pretului unui produs: Retail si grilele, cine si cand. */
export function PriceHistory({ product, onClose }) {
  const { rows: data, error } = useList(`/api/products/${product.id}/price-history/`);
  const rows = data.rows ?? [];
  return (
    <Dialog title={`Istoricul prețului: ${product.name}`} onClose={onClose} footer={<button type="button" className="primary" onClick={onClose}>Închide</button>}>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="scroll">
        <table>
          <thead><tr><th>Când</th><th>Cine</th><th>Grila</th><th className="num">Înainte</th><th className="num">După</th></tr></thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}><td>{when(row.time)}</td><td>{row.user || "—"}</td><td>{row.grid}</td><td className="num">{row.before || "—"}</td><td className="num">{row.after}</td></tr>
            ))}
            {data.rows && !rows.length && <tr><td colSpan={5} className="muted">Prețul nu a fost schimbat din DM.</td></tr>}
          </tbody>
        </table>
      </div>
    </Dialog>
  );
}
