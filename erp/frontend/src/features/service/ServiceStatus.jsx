import React, { useRef, useState } from "react";
import { useReport } from "../../components/Report.jsx";
import { useList } from "../../hooks/useList.js";
import { isAdmin } from "../../layout/menus.js";
import { request } from "../../lib/api.js";
import { when } from "../../lib/device.js";
import { useRefs } from "../../state/refs.js";
import { SystemChecks } from "../admin/Health.jsx";

/** Ce asteapta sa fie facut, ca niste cartonase: titlul, numarul si ecranul pe care se rezolva. Lipsesc cele fara drept. */
export function waitingCards(waiting) {
  return [
    ["incoming", "Facturi primite fără intrare", "incoming"],
    ["efactura", "Facturi trimise cu eroare", "efacturaOutgoing"],
    ["bank", "Rânduri de extras de rezolvat", "bankJournal"],
    ["onec_refused", "Obiecte refuzate de 1C", "sync1c"],
    ["onec_pending", "Așteaptă să plece în 1C", "sync1c"],
    ["tasks_failed", "Sarcini eșuate sau întârziate", "tasks"],
  ].filter(([key]) => waiting[key] !== undefined).map(([key, title, action]) => ({ key, title, action, count: waiting[key] }));
}

/** Rezultatul sarcinii: a esuat, a ramas in urma programului (agent oprit, sarcina blocata) sau a mers. */
export const state = (row) => {
  if (row.ok === false) return "A eșuat";
  if (row.late) return "Întârziată";
  return row.ok === null || row.ok === undefined ? "—" : "A mers";
};
const tone = (row) => (row.ok === false ? "negative" : row.late ? "differs" : "");

/* Stare și sarcini: ce asteapta de la om, sarcinile care ruleaza singure si istoricul lor. */
export function ServiceStatus() {
  const refs = useRefs();
  const admin = isAdmin(refs.me);
  const [version, setVersion] = useState(0);
  const loaded = useList("/api/service/status/", refs.version + version).rows;
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [onlyFailed, setOnlyFailed] = useState(false);
  const taskBlock = useRef(null);
  const data = loaded;
  const act = async (body) => {
    setBusy(body.code);
    try {
      await request("/api/service/status/", { method: "POST", body });
      setError("");
    } catch (e) {
      setError(e.message);
    }
    setBusy("");
    setVersion((value) => value + 1);
  };
  const cards = waitingCards(data.waiting ?? {});
  const tasks = useReport({
    name: "service-tasks", title: "Sarcini automate", rows: data.tasks ?? [], rowKey: (row) => row.code,
    open: admin ? (row) => act({ code: row.code }) : undefined,
    extra: (row) => (admin ? [
      { label: busy === row.code ? "Rulează…" : "Rulează acum", disabled: Boolean(busy), onSelect: () => act({ code: row.code }) },
      ...(row.switchable ? [{ label: row.enabled ? "Oprește sarcina" : "Pornește sarcina", onSelect: () => act({ code: row.code, enabled: !row.enabled }) }] : []),
    ] : []),
    empty: "Nicio sarcină de arătat pentru rolul tău.",
    columns: [
      { key: "title", title: "Sarcina" }, { key: "schedule", title: "Când rulează", value: (row) => row.schedule || "la cerere" },
      { key: "time", title: "Ultima rulare", cell: (row) => (row.time ? when(row.time) : "—") },
      { key: "ok", title: "Rezultat", value: state, tone },
      { key: "message", title: "Ce a făcut" },
    ],
  });
  const history = useReport({
    name: "service-history", title: "Istoricul sarcinilor", rows: (data.history ?? []).filter((row) => !onlyFailed || row.ok === false), rowKey: (row, index) => `${row.code}-${row.time}-${index}`,
    empty: onlyFailed ? "Nicio rulare eșuată." : "Nicio rulare notată încă.",
    columns: [
      { key: "time", title: "Când", cell: (row) => when(row.time) }, { key: "title", title: "Sarcina" },
      { key: "ok", title: "Rezultat", value: state, tone: (row) => (row.ok === false ? "negative" : "") },
      { key: "message", title: "Ce a făcut" },
    ],
  });
  return (
    <section className="content scrolling service-status">
      {error && <p className="error" role="alert">{error}</p>}
      <div className="alert-cards">
        {cards.map((card) => (
          <button
            key={card.key} type="button" className={`alert-card as-button ${card.count ? (card.key === "onec_pending" ? "" : "slow") : "ok"}`}
            disabled={!card.action}
            onClick={() => (card.action === "tasks" ? taskBlock.current?.scrollIntoView({ behavior: "smooth" }) : card.action && refs.actions[card.action]?.())}
          >
            <span>{card.title}</span><strong>{card.count}</strong>
          </button>
        ))}
        {!cards.length && <p className="muted">Rolul tău nu lucrează cu banca, 1C sau e-Factura.</p>}
      </div>
      <SystemChecks checks={data.system} onChanged={() => setVersion((value) => value + 1)} />
      <h3 ref={taskBlock}>Sarcini automate</h3>
      <div className="whole" onKeyDown={tasks.keys}>{tasks.view}{tasks.menu}</div>
      <div className="history-head">
        <h3>Istoricul rulărilor</h3>
        <button type="button" className="toggle" aria-pressed={onlyFailed} onClick={() => setOnlyFailed(!onlyFailed)}>Doar eșuate</button>
      </div>
      <div className="whole" onKeyDown={history.keys}>{history.view}{history.menu}</div>
    </section>
  );
}
