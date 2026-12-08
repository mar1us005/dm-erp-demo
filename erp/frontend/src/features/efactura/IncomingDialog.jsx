import React, { useEffect, useMemo, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { downloadFile, request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";
import { ItemDialog } from "../catalog/ItemDialog.jsx";
import { BLANK_PRODUCT, productDefaults, useProductLists } from "../catalog/ProductFields.jsx";
import { ProductDialog } from "../documents/Nomenclator.jsx";
import { groupPaths } from "../documents/lines.js";
import { realWarehouses } from "../setup/Warehouses.jsx";
import { attentionFirst, cleanName, incomingRows, productFromLine, receiptMapping, searchHint, serviceFromLine, sharedParts, tally, tallyText } from "./incomingRows.js";
import { dayOrDash as day } from "../../lib/dateText.js";

const STATE = { known: "recunoscut", chosen: "ales", proposed: "propus", none: "de ales" };

/**
 * Produsele care lipsesc din nomenclator, create dintr-o data: denumirile vin din factura si se pot corecta, grupa se
 * alege o data pentru toate, codul este urmatorul din seria noastra. Nimic nu se creeaza pana la „Creează produsele”.
 */
function MissingProducts({ rows, onClose, onCreated }) {
  const lists = useProductLists();
  const [names, setNames] = useState(() => Object.fromEntries(rows.map((row) => [row.line.id, row.draft?.name ?? cleanName(row.line.name)])));
  const [skip, setSkip] = useState(() => new Set());
  // Grupa fiecarui produs porneste de la cea a produselor apropiate din nomenclator; „pentru toate” o pune pe toate.
  const [groupOf, setGroupOf] = useState(() => Object.fromEntries(rows.map((row) => [row.line.id, String(row.draft?.group ?? "")])));
  const [group, setGroup] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const paths = useMemo(() => groupPaths(lists.groups), [lists.groups]);
  const wanted = rows.filter((row) => !skip.has(row.line.id));
  const create = async () => {
    setBusy(true);
    setError("");
    const made = {};
    try {
      const defaults = productDefaults(lists);
      for (const row of wanted) {
        const from = productFromLine(row.line, row.draft);
        const { code } = await request("/api/product-code/");
        const vat = lists.vatRates.find((item) => Number(item.rate) === Number(from.vat_rate));
        const saved = await request("/api/products/", { method: "POST", body: {
          ...BLANK_PRODUCT, ...from, code, name: names[row.line.id].trim(), group: groupOf[row.line.id] ? Number(groupOf[row.line.id]) : null,
          unit: from.unit || defaults.unit, vat: vat?.id ?? defaults.vat, currency: defaults.currency,
        } });
        made[row.line.id] = saved.id;
      }
      onCreated(made);
    } catch (e) {
      // Ce s-a creat pana la eroare ramane legat de randul lui; restul se pot relua.
      setError(e.message);
      if (Object.keys(made).length) onCreated(made, true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      title={`Produse noi din factură: ${wanted.length}`} subtitle="Denumirea și grupa sunt propuse după produsele asemănătoare din nomenclator; codul este următorul din serie." onClose={onClose} size="incoming-new"
      footer={<><span className="spacer" /><button type="button" onClick={onClose}>Renunță</button><button type="button" className="primary" disabled={busy || !wanted.length || wanted.some((row) => !names[row.line.id].trim())} onClick={create}>{busy ? "Se creează…" : "Creează produsele"}</button></>}
    >
      {error && <p className="error" role="alert">{error}</p>}
      <label className="incoming-group">Aceeași grupă pentru toate
        <select value={group} onChange={(e) => { setGroup(e.target.value); if (e.target.value) setGroupOf(Object.fromEntries(rows.map((row) => [row.line.id, e.target.value]))); }}>
          <option value="">Fiecare cu grupa propusă</option>
          {paths.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>
      <div className="scroll">
        <table className="incoming-new-table">
          <thead><tr><th>Creez</th><th>Denumirea în nomenclator</th><th>Grupa</th><th>Cum scrie furnizorul</th><th>Fel</th><th>UM</th><th className="num">TVA %</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.line.id} className={skip.has(row.line.id) ? "skipped" : ""}>
                <td><input type="checkbox" aria-label={`Creează ${row.line.name}`} checked={!skip.has(row.line.id)} onChange={(e) => { const next = new Set(skip); if (e.target.checked) next.delete(row.line.id); else next.add(row.line.id); setSkip(next); }} /></td>
                <td><input aria-label="Denumirea în nomenclator" maxLength={250} value={names[row.line.id]} disabled={skip.has(row.line.id)} onChange={(e) => setNames({ ...names, [row.line.id]: e.target.value })} /></td>
                <td>
                  <select aria-label={`Grupa pentru ${row.line.name}`} value={groupOf[row.line.id]} disabled={skip.has(row.line.id)} onChange={(e) => { setGroup(""); setGroupOf({ ...groupOf, [row.line.id]: e.target.value }); }}>
                    <option value="">Fără grupă</option>
                    {paths.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                  </select>
                </td>
                <td className="muted supplier-text" title={row.line.name}>{row.line.name}</td>
                <td>{row.draft?.kind === "service" ? "serviciu" : "produs"}</td>
                <td>{row.draft?.unit ?? (row.line.unit || "buc")}</td><td className="num">{Number(row.line.vat_rate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Dialog>
  );
}

/**
 * Factura primita, deschisa din lista: DM arata ce produs crede ca este fiecare articol al furnizorului. Ce a mai
 * venit o data e recunoscut; ce doar seamana e propus si se confirma; restul se alege din nomenclator sau se creeaza.
 * Cand toate randurile au produs, „Creează intrarea” face ciorna de intrare si tine minte legaturile.
 */
export function IncomingDialog({ invoice, onClose, onCost }) {
  const refs = useRefs();
  const [match, setMatch] = useState(null);
  const [picked, setPicked] = useState({});
  const [confirmed, setConfirmed] = useState(() => new Set());
  const [warehouse, setWarehouse] = useState(() => String(realWarehouses(refs.warehouses).find((w) => w.is_default)?.id ?? ""));
  const [choosing, setChoosing] = useState(null);
  const [creating, setCreating] = useState(null);
  const [supplier, setSupplier] = useState(false);
  const [bulk, setBulk] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true;
    request(`/api/efactura/incoming/${invoice.id}/match/`).then((data) => { if (live) setMatch(data); }).catch((e) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [invoice.id, version]);

  const rows = incomingRows(invoice.lines, match, picked, confirmed);
  const counts = tally(rows);
  const mapping = receiptMapping(rows);
  const productOf = (id) => refs.products.find((p) => p.id === id);
  // Alt produs decat cel propus = propunerea a fost gresita: serverul o tine minte si nu o mai face pentru acest articol.
  const pick = (line, product) => {
    const guess = match?.lines?.find((row) => row.line === line);
    if (guess?.state === "proposed" && guess.product && guess.product !== product) {
      request(`/api/efactura/incoming/${invoice.id}/refuse/`, { method: "POST", body: { line, product: guess.product } }).catch(() => { /* refuzul e doar o ajutare pentru data viitoare */ });
    }
    setPicked((old) => ({ ...old, [line]: product }));
  };
  const confirmAll = () => setConfirmed(new Set(rows.filter((row) => row.state === "proposed").map((row) => row.line.id)));
  const missing = rows.filter((row) => row.state === "none");
  const blocker = !match ? "Se citesc produsele…" : !match.partner ? "Furnizorul nu este încă în agenți." : !warehouse ? "Alege depozitul." : !mapping ? "Mai sunt rânduri fără produs sau propuneri neconfirmate." : "";

  const createReceipt = async () => {
    setBusy(true);
    setError("");
    try {
      const doc = await request(`/api/efactura/incoming/${invoice.id}/receipt/`, { method: "POST", body: { warehouse, mapping } });
      refs.bump();
      onClose();
      refs.openDocument("receipt", doc.id);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };
  const pdf = () => downloadFile(`/api/efactura/incoming/${invoice.id}/pdf/`, `factura-${invoice.seria}-${invoice.number}.pdf`).catch((e) => setError(e.message));
  // Tastele randului: Enter confirma propunerea, F2 alege din nomenclator, Insert creeaza produsul.
  const rowKeys = (event, row) => {
    if (event.key === "Enter" && row.state === "proposed") { event.preventDefault(); setConfirmed(new Set([...confirmed, row.line.id])); }
    else if (event.key === "F2") { event.preventDefault(); setChoosing(row.line); }
    else if (event.key === "Insert") { event.preventDefault(); setCreating(row); }
  };

  return (
    <>
      <Dialog
        title={`Factura ${invoice.seria} ${invoice.number}`} subtitle={`${invoice.supplier_name || invoice.supplier_idno} · ${day(invoice.issued_on)}`}
        onClose={onClose} dirty={Object.keys(picked).length > 0} size="incoming"
        footer={(
          <>
            <span className="incoming-tally" role="status">{match ? tallyText(rows) : "Se citesc produsele…"}</span>
            <span className="spacer" />
            {blocker && match && <span className="muted incoming-blocker">{blocker}</span>}
            <button type="button" onClick={onClose}>Închide</button>
            {onCost && <button type="button" title="Factura de transport sau de vamă: suma fără TVA intră în costul unei intrări de marfă" onClick={onCost}>Este cheltuială pe o intrare…</button>}
            <button type="button" className="primary" disabled={Boolean(blocker) || busy} onClick={createReceipt}>{busy ? "Se creează…" : "Creează intrarea"}</button>
          </>
        )}
      >
        {error && <p className="error" role="alert">{error}</p>}
        <dl className="incoming-facts">
          <div><dt>Furnizor</dt><dd>{invoice.supplier_name || "—"} <span className="muted">{invoice.supplier_idno}</span></dd></div>
          <div><dt>Total cu TVA</dt><dd>{money(invoice.total)} <span className="muted">din care TVA {money(invoice.vat_total)}</span></dd></div>
          <div><dt>Depozit</dt><dd>
            <select aria-label="Depozit" value={warehouse} onChange={(e) => setWarehouse(e.target.value)}>
              <option value="">Alege depozitul</option>
              {realWarehouses(refs.warehouses).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
          </dd></div>
          <div className="end"><button type="button" onClick={pdf}>PDF oficial</button></div>
        </dl>
        {invoice.cost_hint && onCost && (
          <p className="client-warning incoming-supplier" role="status">
            Pare o factură de {invoice.cost_hint === "customs" ? "vamă" : invoice.cost_hint === "transport" ? "transport" : "servicii"}, nu de marfă:
            suma ei intră de obicei în costul unei intrări.
            <button type="button" onClick={onCost}>Este cheltuială pe o intrare…</button>
          </p>
        )}
        {match && !match.partner && (
          <p className="client-warning warn incoming-supplier" role="status">
            Furnizorul cu codul fiscal {invoice.supplier_idno} nu este în agenți. Fără el intrarea nu se poate crea.
            <button type="button" onClick={() => setSupplier(true)}>Creează furnizorul</button>
          </p>
        )}
        {(counts.proposed > 0 || missing.length > 0) && (
          <div className="tools incoming-tools">
            {counts.proposed > 0 && <button type="button" onClick={confirmAll} title="Acceptă toate produsele propuse după denumire">Confirmă {counts.proposed === 1 ? "propunerea" : `cele ${counts.proposed} propuneri`}</button>}
            {missing.length > 0 && <button type="button" onClick={() => setBulk(true)} title="Creează în nomenclator produsele care nu au fost găsite">Creează {missing.length === 1 ? "produsul lipsă" : `cele ${missing.length} produse lipsă`}</button>}
            <span className="muted">Pe rândul ales: Enter confirmă · F2 alt produs · Ins produs nou</span>
          </div>
        )}
        <div className="scroll fill">
          <table className="incoming-lines">
            <thead>
              <tr><th>Nr.</th><th>Cum scrie furnizorul</th><th className="num">Cantitate</th><th className="num" title="Prețul din factură, fără TVA; în intrare se trece cu TVA">Preț fără TVA</th><th className="num">TVA %</th><th>Produsul tău din nomenclator</th><th>Stare</th><th>Ce faci</th></tr>
            </thead>
            <tbody>
              {attentionFirst(rows).map((row) => {
                const product = productOf(row.product);
                const service = row.draft?.kind === "service";
                return (
                  <tr key={row.line.id} className={`m-${row.state}`} tabIndex={0} onKeyDown={(event) => rowKeys(event, row)}>
                    <td>{row.number}</td>
                    <td><span className="article"><strong>{sharedParts(row.line.name, product?.name).map((part, at) => (part.shared ? <mark key={at}>{part.text}</mark> : part.text))}</strong></span>{row.line.code && <span className="muted">cod furnizor: {row.line.code}</span>}</td>
                    <td className="num">{Number(row.line.qty)} {row.line.unit}</td>
                    <td className="num">{money(row.line.price)}</td>
                    <td className="num">{Number(row.line.vat_rate)}</td>
                    <td>
                      {/* Denumirea noastra intreaga, pe cate randuri are nevoie: se compara cu ochii cu cea a furnizorului. */}
                      {product
                        ? <span className="own-product"><span className="muted">{product.code}</span> <strong>{product.name}</strong></span>
                        : <span className="own-product missing">{row.product ? "produs ascuns" : service ? "Pare un serviciu, nu marfă: nu intră în stoc" : "Niciun produs ales"}</span>}
                      {/* Alte produse apropiate, la un clic: de folos cand propunerea nu e cea buna sau cand nu e niciuna. */}
                      {row.state !== "known" && row.candidates.filter((item) => item.product !== row.product).length > 0 && (
                        <span className="near">
                          {row.product ? "sau" : "poate"}
                          {row.candidates.filter((item) => item.product !== row.product).map((item) => (
                            <button key={item.product} type="button" className="link" title="Alege acest produs" onClick={() => pick(row.line.id, item.product)}>{item.name}</button>
                          ))}
                        </span>
                      )}
                    </td>
                    <td><span className={`match-tag m-${row.state}`}>{STATE[row.state]}</span>{row.reason && <small className="match-why">{row.reason}</small>}</td>
                    <td className="row-actions">
                      {row.state === "proposed" && <button type="button" className="confirm" title="Produsul propus este cel bun (Enter)" onClick={() => setConfirmed(new Set([...confirmed, row.line.id]))}>Confirmă</button>}
                      <button type="button" className="link" aria-haspopup="dialog" title="Alege din nomenclator (F2)" onClick={() => setChoosing(row.line)}>{row.product ? "Alt produs" : "Alege produsul"}</button>
                      <button type="button" className="link" aria-haspopup="dialog" title="Creează produsul în nomenclator, completat din factură (Ins)" onClick={() => setCreating(row)}>{service ? "Serviciu nou" : "Produs nou"}</button>
                      {!service && row.state !== "known" && <button type="button" className="link" aria-haspopup="dialog" title="Rândul e o cheltuială (transport, livrare, instalare), nu marfă: se creează ca serviciu și nu intră în stoc" onClick={() => setCreating({ ...row, asService: true })}>Este serviciu</button>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Dialog>
      {choosing && (
        <ProductDialog
          products={refs.products} single buying find={searchHint(choosing.name, refs.products)} onChanged={refs.bump} onClose={() => setChoosing(null)}
          onAdd={(items) => { if (items[0]) pick(choosing.id, items[0].product); setChoosing(null); }}
        />
      )}
      {creating && (
        <ItemDialog
          kind="products" initial={creating.asService ? serviceFromLine(creating.line, creating.draft) : productFromLine(creating.line, creating.draft)}
          note={`${creating.asService || creating.draft?.kind === "service" ? "Serviciu: nu intră în stoc, se trece la cheltuieli. " : ""}Furnizorul scrie: ${creating.line.name}`}
          onClose={() => setCreating(null)} onSaved={(saved) => { refs.bump(); pick(creating.line.id, saved.id); setCreating(null); }}
        />
      )}
      {supplier && (
        <ItemDialog
          kind="partners" initial={match?.supplier ?? { name: invoice.supplier_name, fiscal_code: invoice.supplier_idno }}
          note={`Numele este scris ca în nomenclatorul nostru. În factură: ${invoice.supplier_name || invoice.supplier_idno}`}
          onClose={() => setSupplier(false)} onSaved={() => { refs.bump(); setSupplier(false); setVersion((v) => v + 1); }}
        />
      )}
      {bulk && (
        <MissingProducts
          rows={missing} onClose={() => setBulk(false)}
          onCreated={(made, partial) => { refs.bump(); setPicked((old) => ({ ...old, ...made })); if (!partial) setBulk(false); }}
        />
      )}
    </>
  );
}
