import React, { useState } from "react";
import { usePeriod, useReport } from "../../components/Report.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";

const TIERS = ["fresh", "standard", "slow", "stale"];

/* Vanzatori si bonusuri: bonusul creste cand se vinde marfa proaspata si scade pentru cea veche. */
export function BonusReport() {
  const refs = useRefs();
  const isAdmin = Boolean(refs.me?.areas?.includes("admin"));
  const period = usePeriod("bonus");
  const { from, to } = period;
  const [version, setVersion] = useState(0);
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState("");
  const { rows: data, error: loadError } = useList(`/api/reports/bonus/?date_from=${from}&date_to=${to}`, version);
  const rows = data.rows ?? [];
  const grid = data.grid ?? {};
  const labels = data.labels ?? {};
  const sees = Boolean(data.sees_all);

  const report = useReport({
    name: "bonus", title: `Vânzători și bonusuri, ${from} până la ${to}`, rows, rowKey: (row) => String(row.seller_id),
    empty: "Nicio vânzare în perioada aleasă.",
    columns: [
      { key: "seller", title: "Vânzător" },
      { key: "revenue", title: "Vânzări", num: true, total: true, value: (row) => Number(row.revenue) },
      { key: "margin", title: "Marjă", num: true, total: true, hide: !sees, value: (row) => Number(row.margin) },
      ...TIERS.map((key) => ({
        key, title: labels[key]?.split(" (")[0] ?? key, hint: labels[key], num: true, total: true,
        value: (row) => Number(row.tiers[key].revenue), format: (value) => (value ? money(value) : ""),
      })),
      { key: "bonus", title: "Bonus", num: true, total: true, value: (row) => Number(row.bonus), tone: (row) => (Number(row.bonus) < 0 ? "negative strong" : "strong") },
    ],
  });

  const saveGrid = async (event) => {
    event.preventDefault();
    try {
      await request("/api/settings/bonus/", { method: "PUT", body: editing });
      setEditing(null);
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        {period.bar}
        {report.tools}
        {isAdmin && !editing && <button type="button" onClick={() => setEditing({ ...grid })}>Grila de bonusuri</button>}
      </div>
      {(error || loadError) && <p className="error" role="alert">{error || loadError}</p>}
      {editing && (
        <form className="card grid bonus-grid" onSubmit={saveGrid}>
          {TIERS.map((key) => (
            <label key={key}>{labels[key]}<span className="with-unit"><input type="number" min="0" max="100" step="0.5" value={editing[key]} onChange={(e) => setEditing({ ...editing, [key]: e.target.value })} />% din marjă</span></label>
          ))}
          <label>Penalizare anuală pentru stocul mort (peste 2 ani)<span className="with-unit"><input type="number" min="0" max="100" step="0.5" value={editing.dead_penalty} onChange={(e) => setEditing({ ...editing, dead_penalty: e.target.value })} />% din valoare</span></label>
          <div className="actions"><button type="button" onClick={() => setEditing(null)}>Anulează</button><button className="primary">Salvează grila</button></div>
        </form>
      )}
      <div className="alert-cards">
        {TIERS.map((key) => (
          <div key={key} className={`alert-card ${key === "fresh" ? "ok" : key === "stale" ? "slow" : ""}`}>
            <span>{labels[key]}</span>
            <strong>{grid[key] ?? "—"}<small>% din marjă</small></strong>
          </div>
        ))}
        {sees && data.dead_stock && (
          <div className="alert-card dead">
            <span>Penalizare echipă: stoc mort</span>
            <strong>{money(data.dead_stock.penalty)} <small>lei/an</small></strong>
            <span className="muted">{grid.dead_penalty}% din {money(data.dead_stock.value)} lei blocați peste 2 ani</span>
          </div>
        )}
      </div>
      {report.view}
      {report.menu}
      <p className="muted list-foot">Pe coloanele de vechime: vânzările din marfa care a stat atâtea zile în depozit. Bonusul = procentul grilei din marja fiecărei bucăți. Serviciile intră la tariful pentru marfă curentă.</p>
    </section>
  );
}
