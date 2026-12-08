import React, { useEffect, useRef, useState } from "react";
import { AlertOctagon, AlertTriangle, CheckCircle2, ChevronRight, Info, Plus, Search } from "lucide-react";
import { canCreate, canSee } from "../../layout/menus.js";
import { request } from "../../lib/api.js";
import { STATUS, STATUS_ICON } from "../documents/status.js";
import { useList } from "../../hooks/useList.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { buildSignals } from "./signals.js";
import { change, countFrame, mergeTodo } from "./homeData.js";
import { AgeBar, CashflowChart, GroupMargins, Heatmap, PaceChart, RateLine } from "./charts.jsx";
import { shortMoney } from "./chartMath.js";
import { shownDate } from "../../lib/dateText.js";

const TONE_ICON = { danger: AlertOctagon, warn: AlertTriangle, info: Info, good: CheckCircle2 };

/* Citeste doar ce poate vedea rolul; fara acces raspunsul ramane null. */
function useOptional(url, version) {
  const [data, setData] = useState(null);
  useEffect(() => {
    if (!url) return undefined;
    let live = true;
    request(url).then((value) => live && setData(value)).catch(() => live && setData(null));
    return () => { live = false; };
  }, [url, version]);
  return url ? data : null;
}

/* Suma mare: moneda gri, cifrele subtiri, banii marunti estompati */
function Amount({ value, size = "", label }) {
  const [whole, cents] = money(value).split(",");
  // In timp ce cifra urca, cititorul de ecran aude direct valoarea finala (label).
  return (
    <p className={`amount ${size}`} aria-label={label}>
      <span className="cur" aria-hidden={label ? true : undefined}>MDL</span> <span aria-hidden={label ? true : undefined}>{whole}<span className="cents">,{cents}</span></span>
    </p>
  );
}

function CardHead({ title, note, action }) {
  return (
    <header className="card-head">
      <h2>{title}</h2>
      {note && <span className="muted">{note}</span>}
      {action && <button className="ghost" onClick={action.run}>{action.title}</button>}
    </header>
  );
}

/* De rezolvat azi: tot ce asteapta o mana de om, cele urgente primele. */
function Todo({ server, actions }) {
  const refs = useRefs();
  const company = refs.companies[0]?.id;
  const sees = (area) => company && canSee(refs.me, area);
  const outgoing = useOptional(sees("efactura") ? `/api/efactura/outgoing/?company=${company}` : null, refs.version);
  const incoming = useOptional(sees("incoming") ? "/api/efactura/incoming/" : null, refs.version);
  const sync = useOptional(sees("sync1c") ? `/api/sync1c/summary/?company=${company}` : null, refs.version);
  const backup = useOptional(refs.me.areas?.includes("admin") ? "/api/backup-status/" : null, refs.version);
  const items = mergeTodo(server, buildSignals({ drafts: 0, outgoing, incoming, sync, backup }));
  const open = items.filter((item) => item.tone !== "good").length;
  return (
    <section className="tile todo">
      <CardHead title="De rezolvat azi" note={open ? `${open} ${open === 1 ? "subiect" : "subiecte"}` : "Totul e în regulă"} />
      <ul className="signals todo-grid" aria-label="De rezolvat azi">
        {items.map((item, index) => {
          const Icon = TONE_ICON[item.tone];
          const run = item.action && actions[item.action];
          return (
            <li key={item.text} style={{ animationDelay: `${index * 50}ms` }}>
              <button className="signal" onClick={() => run?.()} disabled={!run}>
                <span className={`signal-icon ${item.tone}`}><Icon size={17} aria-hidden="true" /></span>
                <span className="signal-text">{item.text}{item.amount != null && Number(item.amount) > 0 && <small>{money(item.amount)} MDL</small>}</span>
                {run && <ChevronRight size={16} aria-hidden="true" className="go" />}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/* Cifra cheie urca in 0,7 secunde la deschiderea paginii; la o actualizare, de la valoarea veche la cea noua.
   Cu „mișcare redusă” din sistem, cifra apare direct. */
const COUNT_MS = 700;
function useCountUp(target) {
  const to = Number(target) || 0;
  const [shown, setShown] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce || typeof requestAnimationFrame === "undefined") {
      from.current = to;
      setShown(to);
      return undefined;
    }
    const begin = from.current;
    const start = performance.now();
    let frame = 0;
    const step = (now) => {
      const t = (now - start) / COUNT_MS;
      setShown(countFrame(begin, to, t));
      if (t < 1) frame = requestAnimationFrame(step);
      else from.current = to;
    };
    frame = requestAnimationFrame(step);
    // Plasa de siguranta: daca browserul nu deseneaza (fereastra in fundal, minimizata), cifra ajunge oricum la valoarea ei.
    const settle = setTimeout(() => { cancelAnimationFrame(frame); from.current = to; setShown(to); }, COUNT_MS + 100);
    return () => { cancelAnimationFrame(frame); clearTimeout(settle); from.current = to; };
  }, [to]);
  return shown;
}

function Kpi({ title, value, note, tone, onOpen, today }) {
  const counted = useCountUp(value);
  const body = (
    <>
      <span className="kpi-title">{title}</span>
      <Amount value={counted} size="lg" label={`${money(value)} MDL`} />
      {today != null && <span className="kpi-today">Azi <b>{money(today)}</b> MDL</span>}
      {note && <span className={`kpi-note ${tone ?? ""}`}>{note}</span>}
    </>
  );
  return onOpen
    ? <button className="kpi" onClick={onOpen}>{body}</button>
    : <div className="kpi">{body}</div>;
}

function Kpis({ kpis, actions }) {
  if (!kpis) return null;
  const has = (key) => kpis[key] != null;
  const delta = has("sales_month") ? change(kpis.sales_month, kpis.sales_previous) : null;
  const marginShare = has("margin_month") && Number(kpis.sales_month) ? Math.round((kpis.margin_month / kpis.sales_month) * 100) : null;
  const cards = [
    // Vanzarile de azi stau in cartonasul lunii: o cifra mai putin, aceeasi informatie.
    has("sales_month") && (
      <Kpi key="month" title="Vânzări luna aceasta" value={kpis.sales_month} today={has("sales_today") ? kpis.sales_today : null}
        note={delta == null ? "luna trecută, în aceleași zile: nimic" : `${delta > 0 ? "+" : ""}${delta}% față de luna trecută, în aceleași zile`}
        tone={delta == null ? "" : delta >= 0 ? "up" : "down"} onOpen={actions.profit} />
    ),
    has("margin_month") && <Kpi key="margin" title="Marja lunii" value={kpis.margin_month} note={marginShare == null ? null : `${marginShare}% din vânzări`} onOpen={actions.profit} />,
    has("money") && <Kpi key="money" title="Bani disponibili" value={kpis.money} onOpen={actions.accountCard} />,
    has("receivables") && <Kpi key="debt" title="Clienții ne datorează" value={kpis.receivables} onOpen={actions.receivables} />,
    has("payables") && <Kpi key="owe" title="Datorăm furnizorilor" value={kpis.payables} onOpen={actions.payables} />,
    has("stock_value") && (
      <Kpi key="stock" title="Stoc la cost" value={kpis.stock_value}
        note={Number(kpis.stock_old) ? `${money(kpis.stock_old)} MDL stau peste 30 de zile` : "nimic nu stă peste 30 de zile"}
        tone={Number(kpis.stock_old) ? "down" : ""} onOpen={actions.aging} />
    ),
  ].filter(Boolean);
  return cards.length ? <section className="kpis" aria-label="Cifre cheie">{cards}</section> : null;
}

function TopList({ title, rows }) {
  const highest = Math.max(...rows.map((row) => Number(row.revenue)), 0);
  return (
    <div className="top-list">
      <h3>{title}</h3>
      {rows.length ? (
        <ol>
          {rows.map((row) => (
            <li key={row.label}>
              <span className="top-label" title={row.label}>{row.label}</span>
              <b>{money(row.revenue)}</b>
              <span className="top-bar" style={{ width: highest ? `${(row.revenue / highest) * 100}%` : 0 }} aria-hidden="true" />
            </li>
          ))}
        </ol>
      ) : <p className="muted empty">Nicio vânzare luna aceasta.</p>}
    </div>
  );
}

function Tops({ tops }) {
  if (!tops?.products) return null;
  return (
    <section className="tile tops">
      <CardHead title="Topul lunii" note="după vânzări, MDL" />
      <div className="top-grid">
        <TopList title="Produse" rows={tops.products} />
        <TopList title="Clienți" rows={tops.clients} />
        {tops.sellers && <TopList title="Vânzători" rows={tops.sellers} />}
      </div>
    </section>
  );
}

/* Blocul rolului: vanzatorul isi vede ofertele, rezervarile si bonusul; depozitul, munca lui din luna. */
// Operatorul (ca vanzatorul de odinioara) isi vede munca lui; depozitarul, munca depozitului.
const OWN_WORK = ["operator", "seller"];

function Mine({ role, mine, actions }) {
  if (!mine || !Object.keys(mine).length) return null;
  const own = OWN_WORK.includes(role);
  const rows = own
    ? [["Oferte în așteptare", mine.offers, () => actions.journal("offer", "Oferte")], ["Rezervări active", mine.reservations, () => actions.journal("reservation", "Rezervări")]]
    : [["Intrări luna aceasta", mine.receipts_month, () => actions.journal("receipt", "Intrări")], ["Asamblări luna aceasta", mine.assemblies_month, () => actions.journal("assembly", "Asamblări")], ["Serii în garanție (RMA)", mine.rma, actions.serials]];
  return (
    <section className="tile mine">
      <CardHead title={own ? "Munca mea" : "Depozitul"} />
      <ul className="rows">
        {rows.map(([label, value, run]) => (
          <li key={label}><button className="link-row" onClick={run}><span>{label}</span><b>{value ?? 0}</b></button></li>
        ))}
      </ul>
      {own && (
        <button className="kpi accent-kpi" onClick={actions.bonus}>
          <span className="kpi-title">Bonusul meu, luna aceasta</span>
          <Amount value={mine.bonus} size="lg" />
        </button>
      )}
    </section>
  );
}

/* Ritmul lunii: linia vanzarilor cumulate si unde ajunge luna; alaturi, marja pe grupe. */
function Pace({ charts, actions }) {
  const pace = charts?.pace;
  if (!pace) return null;
  const done = Number(pace.current.at(-1) ?? 0);
  const before = Number(pace.previous[Math.min(pace.current.length, pace.previous.length) - 1] ?? 0);
  const ahead = before ? Math.round(((done - before) / before) * 100) : null;
  return (
    <section className="home-zone">
      <section className="tile wide">
        <CardHead title="Ritmul lunii" note="vânzări cumulate, MDL" action={{ title: "Profitul", run: actions.profit }} />
        <p className="zone-lead">
          În ritmul de acum închizi luna la <b>{money(pace.forecast)} MDL</b>
          {pace.previous_total > 0 && <> față de {money(pace.previous_total)} luna trecută</>}.
          {ahead !== null && <span className={ahead >= 0 ? "up" : "down"}> {ahead >= 0 ? "+" : ""}{ahead}% față de aceleași zile.</span>}
        </p>
        <ul className="legend" aria-hidden="true"><li><i className="sw now" />Luna aceasta</li><li><i className="sw before" />Luna trecută</li><li><i className="sw forecast" />Estimare</li></ul>
        <PaceChart pace={pace} />
      </section>
      {charts.groups && (
        <section className="tile">
          <CardHead title="Marja pe grupe" note="luna aceasta" />
          <p className="muted small">Bara deschisă: vânzările grupei. Partea violet: marja.</p>
          <GroupMargins rows={charts.groups} />
        </section>
      )}
    </section>
  );
}

/* Banii: soldul previzionat pe 14 zile si cine datoreaza, pe vechime. */
function Money({ charts, actions }) {
  const flow = charts?.cashflow;
  const debts = charts?.receivables;
  if (!flow && !debts) return null;
  return (
    <section className="home-zone">
      {flow && (
        <section className="tile wide">
          <CardHead title="Banii în următoarele 14 zile" note="sold previzionat, MDL" action={{ title: "De plătit", run: actions.payables }} />
          <p className="zone-lead">
            Azi <b>{money(flow.start)}</b>; peste 14 zile <b>{money(flow.days.at(-1).balance)}</b>.
            {Number(flow.lowest.balance) < 0
              ? <span className="down"> Pe {flow.lowest.date.slice(8, 10)}.{flow.lowest.date.slice(5, 7)} soldul ar coborî la {money(flow.lowest.balance)}.</span>
              : <span className="muted"> Cel mai jos: {money(flow.lowest.balance)}.</span>}
          </p>
          <CashflowChart flow={flow} />
          <p className="muted small">
            Intră facturile clienților la scadență și ies intrările de plătit furnizorilor.
            {Number(flow.overdue_in) > 0 && <> Clienții au deja întârziate {money(flow.overdue_in)} MDL.</>}
            {Number(flow.overdue_out) > 0 && <> Furnizorilor le datorezi deja {money(flow.overdue_out)} MDL peste termen.</>}
          </p>
        </section>
      )}
      {debts && (
        <section className="tile">
          <CardHead title="Cine ne datorează" action={{ title: "Tot", run: actions.receivables }} />
          <AgeBar buckets={debts.buckets} tones={["t-ok", "t-late1", "t-late2", "t-late3", "t-late4"]} label="Datoriile clienților pe vechime" />
          <ul className="rows compact">
            {debts.top.map((row) => <li key={row.partner}><span title={row.name}>{row.name}</span><b className={Number(row.overdue) > 0 ? "negative" : ""}>{shortMoney(Number(row.overdue) > 0 ? row.overdue : row.total)}</b></li>)}
            {!debts.top.length && <li className="muted">Nicio factură neplătită.</li>}
          </ul>
        </section>
      )}
    </section>
  );
}

/* Marfa: banii blocati in stoc pe vechime, ce e mai scump decat piata si cursul BNM. */
function Goods({ charts, actions }) {
  const stock = charts?.stock;
  const market = charts?.market;
  const rates = charts?.rates;
  if (!stock && !market && !rates) return null;
  return (
    <section className="home-zone three">
      {stock && (
        <section className="tile">
          <CardHead title="Stocul pe vechime" note="la cost" action={{ title: "Vechimea", run: actions.aging }} />
          <AgeBar buckets={stock.buckets} tones={["t-s1", "t-s2", "t-s3", "t-s4", "t-s5", "t-s6"]} label="Valoarea stocului pe vechime" />
          <ul className="rows compact">
            {stock.top.map((row) => <li key={row.code}><span title={row.name}>{row.name}</span><b>{row.days} zile</b></li>)}
          </ul>
        </section>
      )}
      {market && (
        <section className="tile">
          <CardHead title="Mai scumpi decât piața" note={market.count ? `${market.count} produse` : ""} action={{ title: "Prețuri", run: actions.prices }} />
          <ul className="rows compact">
            {market.top.map((row) => (
              <li key={row.product} title={`Noi: ${money(row.ours)} MDL; cel mai mic la concurenți: ${money(row.market)} MDL (${row.site})`}>
                <span>{row.name}</span><b className="negative">+{String(row.diff).replace(".", ",")}%</b>
              </li>
            ))}
            {!market.top.length && <li className="muted">Niciun produs peste prețul pieței, după ultima citire.</li>}
          </ul>
        </section>
      )}
      {rates && (rates.USD?.length || rates.EUR?.length) ? (
        <section className="tile">
          <CardHead title="Cursul BNM" note="ultimele 30 de zile" />
          <RateLine code="USD" rows={rates.USD} />
          <RateLine code="EUR" rows={rates.EUR} />
        </section>
      ) : null}
    </section>
  );
}

/* Pagina de start: ce e de rezolvat, cifrele cheie, ultimele 30 de zile, topurile, apoi ultimele documente. */
export function Home({ actions }) {
  const refs = useRefs();
  const data = useOptional("/api/home/", refs.version);
  const recent = useList("/api/documents/?limit=6&auto=0", refs.version).rows;
  const hour = new Date().getHours();
  // Lumina de sub mouse: cartonasul primeste pozitia cursorului, iar CSS-ul deseneaza pata acolo.
  const glow = (event) => {
    const card = event.target.closest?.(".kpi, .tile");
    if (!card) return;
    const box = card.getBoundingClientRect();
    card.style.setProperty("--mx", `${event.clientX - box.left}px`);
    card.style.setProperty("--my", `${event.clientY - box.top}px`);
  };
  const greeting = hour < 11 ? "Bună dimineața" : hour < 18 ? "Bună ziua" : "Bună seara";
  return (
    <section className="home" onMouseMove={glow}>
      <header className="home-head">
        <div>
          <h1>{greeting}, {refs.me.name || refs.me.username}!</h1>
          <p>{new Date().toLocaleDateString("ro-MD", { weekday: "long", day: "numeric", month: "long" })}. {refs.companies[0]?.name ?? "Firma"}</p>
        </div>
        <div className="home-actions">
          <button className="search-open" onClick={actions.search}><Search size={16} aria-hidden="true" />Caută<kbd>Ctrl K</kbd></button>
          {canCreate(refs.me, "receipt") && <button onClick={() => refs.openDocument("receipt")}>Intrare nouă</button>}
          {canCreate(refs.me, "invoice") && <button className="primary big" onClick={() => refs.openDocument("invoice")}><Plus size={17} aria-hidden="true" />Factură nouă</button>}
        </div>
      </header>
      <Todo server={data?.todo} actions={actions} />
      <Kpis kpis={data?.kpis} actions={actions} />
      <Pace charts={data?.charts} actions={actions} />
      <Money charts={data?.charts} actions={actions} />
      <Goods charts={data?.charts} actions={actions} />
      <div className="home-zone">
        {data?.charts?.heatmap && (
          <section className="tile wide">
            <CardHead title="Când se vinde" note="ultimele 90 de zile" />
            <Heatmap heat={data.charts.heatmap} />
          </section>
        )}
        <Mine role={data?.role} mine={data?.mine} actions={actions} />
      </div>
      <Tops tops={data?.tops} />
      <section className="tile recent">
        <CardHead title="Ultimele documente" action={{ title: "Vezi jurnalul", run: () => actions.journal() }} />
        <div className="scroll">
          <table>
            <thead><tr><th></th><th>Document</th><th>Nr.</th><th>Data</th><th>Partener</th><th className="num">Sumă, MDL</th></tr></thead>
            <tbody>
              {recent.map((row) => (
                <tr key={row.id} onDoubleClick={() => refs.openDocument(row.doc_type, row.id)}>
                  <td className={`icon ${row.status}`} title={STATUS[row.status]}>{STATUS_ICON[row.status]}</td>
                  <td>{refs.types.find((t) => t.code === row.doc_type)?.title ?? row.doc_type}</td>
                  <td>{row.number || "—"}</td><td>{shownDate(row.date)}</td><td>{row.partner_name}</td><td className="num">{Number(row.total) ? money(row.total) : "—"}</td>
                </tr>
              ))}
              {!recent.length && <tr><td colSpan="6" className="muted">Nu există documente. Începe cu o intrare de marfă.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </section>
  );
}
