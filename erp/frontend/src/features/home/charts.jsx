import React, { useLayoutEffect, useRef, useState } from "react";
import { money } from "../../lib/format.js";
import { WEEKDAYS, heatLevels, linePoints, niceMax, pathOf, shares, shortMoney } from "./chartMath.js";

/* Graficele paginii de start, desenate ca SVG pe latimea reala a cartonasului (textul nu se deformeaza).
   Culori din tema: luna aceasta / valoarea = violet, comparatia = gri, intarzierea = rosu. Fiecare grafic are
   un text pentru cititorul de ecran si o eticheta la trecerea mouse-ului. */

function useWidth(fallback = 600) {
  const ref = useRef(null);
  const [width, setWidth] = useState(fallback);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    const measure = () => setWidth(Math.max(240, Math.round(node.getBoundingClientRect().width)));
    measure();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

const day = (iso) => `${String(iso).slice(8, 10)}.${String(iso).slice(5, 7)}`;

/* Ritmul lunii: vanzarile cumulate, luna aceasta (violet) fata de luna trecuta (gri, punctat), si estimarea pana la final. */
export function PaceChart({ pace }) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState(null);
  if (!pace) return null;
  const height = 190;
  const pad = { left: 46, right: 74, top: 14, bottom: 24 };
  const inner = { w: width - pad.left - pad.right, h: height - pad.top - pad.bottom };
  const count = Math.max(pace.days, pace.previous.length);
  const max = niceMax(Math.max(Number(pace.forecast), ...pace.previous.map(Number), ...pace.current.map(Number)));
  const place = (values) => linePoints(values, { width: inner.w, height: inner.h, count, max });
  const now = place(pace.current);
  const before = place(pace.previous);
  const last = now[now.length - 1];
  const end = [inner.w, inner.h - (Number(pace.forecast) / max) * inner.h];
  const ticks = [0, max / 2, max];
  const pick = (event) => {
    const box = event.currentTarget.getBoundingClientRect();
    const index = Math.round(((event.clientX - box.left - pad.left) / inner.w) * (count - 1));
    setHover(Math.max(0, Math.min(count - 1, index)));
  };
  const valueAt = (list, index) => (index < list.length ? list[index] : null);
  return (
    <div ref={ref} className="hc-wrap">
      <svg width={width} height={height} role="img" aria-label={`Vânzări cumulate luna aceasta ${money(pace.current.at(-1) ?? 0)} MDL, luna trecută în total ${money(pace.previous_total)} MDL, estimare ${money(pace.forecast)} MDL`}
        onMouseMove={pick} onMouseLeave={() => setHover(null)}>
        <g transform={`translate(${pad.left},${pad.top})`}>
          {ticks.map((tick) => (
            <g key={tick}>
              <line className="hc-grid" x1={0} x2={inner.w} y1={inner.h - (tick / max) * inner.h} y2={inner.h - (tick / max) * inner.h} />
              <text className="hc-axis" x={-8} y={inner.h - (tick / max) * inner.h} dy="0.32em" textAnchor="end">{shortMoney(tick)}</text>
            </g>
          ))}
          {[1, 10, 20, count].map((label) => (
            <text key={label} className="hc-axis" x={((label - 1) / (count - 1 || 1)) * inner.w} y={inner.h + 16} textAnchor="middle">{label}</text>
          ))}
          <path className="hc-line hc-before" d={pathOf(before)} />
          {last && <path className="hc-line hc-forecast" d={`M${last[0]},${last[1]} L${end[0]},${end[1]}`} />}
          <path className="hc-line hc-now" d={pathOf(now)} />
          {last && <circle className="hc-dot" cx={last[0]} cy={last[1]} r={4.5} />}
          {before.length > 0 && <text className="hc-label muted" x={inner.w + 8} y={before.at(-1)[1] - 8} dy="0.32em">luna trecută</text>}
          <text className="hc-label" x={inner.w + 8} y={end[1]} dy="0.32em">estimare</text>
          {hover !== null && (
            <g>
              <line className="hc-cross" x1={(hover / (count - 1 || 1)) * inner.w} x2={(hover / (count - 1 || 1)) * inner.w} y1={0} y2={inner.h} />
              {valueAt(now, hover) && <circle className="hc-dot" cx={now[hover][0]} cy={now[hover][1]} r={4} />}
              {valueAt(before, hover) && <circle className="hc-dot before" cx={before[hover][0]} cy={before[hover][1]} r={4} />}
            </g>
          )}
        </g>
      </svg>
      {hover !== null && (
        <div className="hc-tip" style={{ left: Math.min(pad.left + (hover / (count - 1 || 1)) * inner.w, width - 170) }}>
          <b>Ziua {hover + 1}</b>
          {valueAt(pace.current, hover) !== null && <span><i className="sw now" />Luna aceasta {money(pace.current[hover])}</span>}
          {valueAt(pace.previous, hover) !== null && <span><i className="sw before" />Luna trecută {money(pace.previous[hover])}</span>}
        </div>
      )}
    </div>
  );
}

/* Banii in urmatoarele 14 zile: soldul previzionat ca linie, zilele cu incasari si plati marcate, sub zero in rosu. */
export function CashflowChart({ flow }) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState(null);
  if (!flow?.days?.length) return null;
  const height = 170;
  const pad = { left: 52, right: 14, top: 12, bottom: 24 };
  const inner = { w: width - pad.left - pad.right, h: height - pad.top - pad.bottom };
  const values = [Number(flow.start), ...flow.days.map((row) => Number(row.balance))];
  const low = Math.min(0, ...values);
  const high = niceMax(Math.max(...values, 1));
  const min = low < 0 ? -niceMax(-low) : 0;
  const count = flow.days.length;
  const points = linePoints(flow.days.map((row) => row.balance), { width: inner.w, height: inner.h, count, max: high, min });
  const zero = inner.h - ((0 - min) / (high - min)) * inner.h;
  const area = `${pathOf(points)} L${points.at(-1)[0]},${inner.h} L0,${inner.h} Z`;
  const pick = (event) => {
    const box = event.currentTarget.getBoundingClientRect();
    setHover(Math.max(0, Math.min(count - 1, Math.round(((event.clientX - box.left - pad.left) / inner.w) * (count - 1)))));
  };
  const row = hover !== null ? flow.days[hover] : null;
  return (
    <div ref={ref} className="hc-wrap">
      <svg width={width} height={height} role="img" aria-label={`Sold previzionat peste 14 zile: ${money(flow.days.at(-1).balance)} MDL; cel mai jos ${money(flow.lowest.balance)} MDL pe ${day(flow.lowest.date)}`}
        onMouseMove={pick} onMouseLeave={() => setHover(null)}>
        <defs>
          <clipPath id="hc-below"><rect x={0} y={zero} width={inner.w} height={Math.max(0, inner.h - zero)} /></clipPath>
        </defs>
        <g transform={`translate(${pad.left},${pad.top})`}>
          {[min, (min + high) / 2, high].map((tick) => (
            <g key={tick}>
              <line className="hc-grid" x1={0} x2={inner.w} y1={inner.h - ((tick - min) / (high - min)) * inner.h} y2={inner.h - ((tick - min) / (high - min)) * inner.h} />
              <text className="hc-axis" x={-8} y={inner.h - ((tick - min) / (high - min)) * inner.h} dy="0.32em" textAnchor="end">{shortMoney(tick)}</text>
            </g>
          ))}
          {min < 0 && <line className="hc-zero" x1={0} x2={inner.w} y1={zero} y2={zero} />}
          <path className="hc-area" d={area} />
          <path className="hc-line hc-now" d={pathOf(points)} />
          <path className="hc-line hc-negative" d={pathOf(points)} clipPath="url(#hc-below)" />
          {flow.days.map((item, index) => (Number(item.in) > 0 || Number(item.out) > 0) && (
            <circle key={item.date} className={`hc-dot ${Number(item.out) > Number(item.in) ? "out" : ""}`} cx={points[index][0]} cy={points[index][1]} r={3.5} />
          ))}
          {flow.days.map((item, index) => index % 2 === 0 && (
            <text key={item.date} className="hc-axis" x={points[index][0]} y={inner.h + 16} textAnchor="middle">{day(item.date)}</text>
          ))}
          {hover !== null && <line className="hc-cross" x1={points[hover][0]} x2={points[hover][0]} y1={0} y2={inner.h} />}
        </g>
      </svg>
      {row && (
        <div className="hc-tip" style={{ left: Math.min(pad.left + points[hover][0], width - 180) }}>
          <b>{day(row.date)}: {money(row.balance)} MDL</b>
          {Number(row.in) > 0 && <span>Încasări la scadență +{money(row.in)}</span>}
          {Number(row.out) > 0 && <span>De plătit furnizorilor −{money(row.out)}</span>}
          {!Number(row.in) && !Number(row.out) && <span className="muted">Nicio scadență în ziua asta</span>}
        </div>
      )}
    </div>
  );
}

/* O bara stivuita pe vechime (datorii, stoc), cu legenda dedesubt: eticheta si suma fiecarei parti. */
export function AgeBar({ buckets, tones, label }) {
  const parts = shares(buckets);
  const total = parts.reduce((sum, part) => sum + Math.max(Number(part.value) || 0, 0), 0);
  return (
    <div className="age">
      <div className="age-bar" role="img" aria-label={`${label}: ${parts.filter((p) => p.share > 0).map((p) => `${p.label} ${money(p.value)} MDL`).join(", ") || "nimic"}`}>
        {total > 0 ? parts.map((part, index) => part.share > 0 && (
          <span key={part.label} className={`age-part ${tones[index]}`} style={{ width: `${part.share}%` }} title={`${part.label}: ${money(part.value)} MDL (${Math.round(part.share)}%)`} />
        )) : <span className="age-part none" style={{ width: "100%" }} />}
      </div>
      <ul className="age-legend">
        {parts.map((part, index) => (
          <li key={part.label} className={Number(part.value) > 0 ? "" : "zero"}>
            <i className={`age-swatch ${tones[index]}`} aria-hidden="true" />
            <span>{part.label}</span>
            <b>{shortMoney(part.value)}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* Marja pe grupe: bara deschisa = vanzarile grupei, partea violet = marja; procentul in dreapta. */
export function GroupMargins({ rows }) {
  if (!rows?.length) return <p className="muted empty">Nicio vânzare luna aceasta.</p>;
  const top = Math.max(...rows.map((row) => Number(row.revenue)), 1);
  return (
    <ul className="gm">
      {rows.map((row) => (
        <li key={row.label} title={`${row.label}: vânzări ${money(row.revenue)} MDL, marjă ${money(row.margin)} MDL`}>
          <span className="gm-label">{row.label}</span>
          <span className="gm-track" aria-hidden="true">
            <span className="gm-revenue" style={{ width: `${(Number(row.revenue) / top) * 100}%` }}>
              <span className="gm-margin" style={{ width: `${Math.max(0, Math.min(100, (Number(row.margin) / Number(row.revenue || 1)) * 100))}%` }} />
            </span>
          </span>
          <b className={Number(row.percent) < 0 ? "negative" : ""}>{row.percent == null ? "—" : `${String(row.percent).replace(".", ",")}%`}</b>
        </li>
      ))}
    </ul>
  );
}

/* Cand se vinde: zilele saptamanii pe randuri, orele pe coloane; cu cat mai inchis, cu atat mai mult. */
export function Heatmap({ heat }) {
  const [hover, setHover] = useState(null);
  if (!heat) return null;
  const levels = heatLevels(heat.cells);
  const empty = levels.every((row) => row.every((level) => level === 0));
  if (empty) return <p className="muted empty">Nicio vânzare în ultimele {heat.days} de zile.</p>;
  return (
    <div className="heat" onMouseLeave={() => setHover(null)}>
      <div className="heat-grid" style={{ gridTemplateColumns: `72px repeat(${heat.hours.length}, minmax(0, 1fr))` }} role="img"
        aria-label={`Vânzările din ultimele ${heat.days} de zile pe zile și ore; cel mai mult se vinde în celulele cele mai închise`}>
        {WEEKDAYS.map((name, row) => (
          <React.Fragment key={name}>
            <span className="heat-day">{name}</span>
            {heat.cells[row].map((value, column) => (
              <span key={column} className={`heat-cell l${levels[row][column]}`} onMouseEnter={() => setHover({ row, column, value })} />
            ))}
          </React.Fragment>
        ))}
        <span />
        {heat.hours.map((hour, index) => <span key={hour} className="heat-hour">{index % 2 === 0 ? hour : ""}</span>)}
      </div>
      <p className="heat-note">
        {hover ? <><b>{WEEKDAYS[hover.row]}, ora {heat.hours[hover.column]}</b> {money(hover.value)} MDL în {heat.days} de zile</>
          : <span className="muted">Mai închis = mai multe vânzări. Treci cu mouse-ul peste o căsuță pentru suma ei.</span>}
      </p>
    </div>
  );
}

/* Cursul BNM: o linie mica pe 30 de zile, cu ultima valoare si schimbarea fata de inceputul perioadei. */
export function RateLine({ code, rows }) {
  const [ref, width] = useWidth(200);
  if (!rows?.length) return null;
  const values = rows.map((row) => Number(row.rate));
  const low = Math.min(...values);
  const high = Math.max(...values);
  const height = 44;
  const points = linePoints(values, { width, height: height - 6, count: values.length, max: high === low ? high + 0.01 : high, min: low });
  const change = values.at(-1) - values[0];
  return (
    <div ref={ref} className="rate">
      <div className="rate-head">
        <span>{code}</span>
        <b>{values.at(-1).toLocaleString("ro-MD", { minimumFractionDigits: 4, maximumFractionDigits: 4 })}</b>
        <small className={change > 0 ? "up" : change < 0 ? "down" : ""}>{change > 0 ? "+" : ""}{change.toLocaleString("ro-MD", { maximumFractionDigits: 4 })}</small>
      </div>
      <svg width={width} height={height} role="img" aria-label={`Cursul ${code} în ultimele 30 de zile: de la ${values[0]} la ${values.at(-1)}`}>
        <path className="hc-line hc-now thin" d={pathOf(points.map(([x, y]) => [x, y + 3]))} />
      </svg>
    </div>
  );
}
