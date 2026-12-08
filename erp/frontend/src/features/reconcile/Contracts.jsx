import React, { useMemo, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { Picker } from "../../components/Picker.jsx";
import { DetailPane, InlineText, Mark, useRowList, useUndo } from "../../components/RowList.jsx";
import { SortHeader } from "../../components/SortHeader.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { useSorted } from "../../lib/sort.js";
import { useRefs } from "../../state/refs.js";
import { BLANK, CONTRACT_KINDS, ContractFields, contractBody, contractWarning } from "./PartnerContracts.jsx";
import { dayOrDash as day } from "../../lib/dateText.js";

const FILTERS = [["open", "Active"], ["soon", "Expiră"], ["closed", "Închise"], ["all", "Toate"]];
const kindName = (code) => CONTRACT_KINDS.find(([key]) => key === code)?.[1] ?? code;

/** Ce contracte intra intr-un filtru: active, cu termen aproape sau depasit, inchise. */
export function contractsFor(contracts, filter, today = new Date()) {
  if (filter === "open") return contracts.filter((c) => !c.closed);
  if (filter === "closed") return contracts.filter((c) => c.closed);
  if (filter === "soon") return contracts.filter((c) => contractWarning(c, today));
  return contracts;
}

/* Toate contractele, peste parteneri. Se creeaza si se modifica direct de aici sau din fisa partenerului. */
export function Contracts() {
  const refs = useRefs();
  const { rows, error, setError, reload } = useList("/api/contracts/", refs.version);
  const [filter, setFilter] = useRemembered("contracts", "filter", "open");
  const [text, setText] = useRemembered("contracts", "search", "");
  const [editing, setEditing] = useState(null);
  const [inline, setInline] = useState(null);
  const undo = useUndo();
  const live = rows.filter((c) => !undo.hidden.has(c.id));
  const names = useMemo(() => new Map(refs.partners.map((p) => [p.id, p.name])), [refs.partners]);
  const partners = useMemo(() => refs.partners.map((p) => ({ value: p.id, label: p.name, hint: p.fiscal_code })), [refs.partners]);
  const needle = text.trim().toLowerCase();
  const shown = contractsFor(live, filter)
    .map((c) => ({ ...c, partner_name: names.get(c.partner) ?? "—", state: c.closed ? "Închis" : contractWarning(c) || "Activ" }))
    .filter((c) => !needle || `${c.partner_name} ${c.name} ${c.number}`.toLowerCase().includes(needle));
  const table = useSorted(shown, "partner_name", undefined, "contracts");
  const edit = (c) => setEditing({ ...BLANK, ...c, payment_days: c.payment_days ?? "", signed: c.signed ?? "", ends: c.ends ?? "", note: c.note ?? "" });
  const patch = async (c, body) => {
    try {
      await request(`/api/contracts/${c.id}/`, { method: "PATCH", body });
      setError("");
      reload();
    } catch (e) {
      setError(e.message);
    }
  };
  const save = async (event) => {
    event.preventDefault();
    try {
      const { id } = editing;
      const data = Object.fromEntries(Object.entries(editing).filter(([key]) => !["id", "partner_name", "state", "error"].includes(key)));
      const saved = await request(id ? `/api/contracts/${id}/` : "/api/contracts/", { method: id ? "PATCH" : "POST", body: contractBody(data) });
      setEditing(null);
      setError("");
      reload();
      list.select(saved.id);
    } catch (e) {
      setEditing({ ...editing, error: e.message });
    }
  };
  const each = async (group, body) => {
    try {
      for (const c of group) await request(`/api/contracts/${c.id}/`, { method: "PATCH", body: body(c) });
      setError("");
    } catch (e) {
      setError(e.message);
    }
    reload();
  };
  const fresh = () => setEditing({ ...BLANK, partner: "" });
  const remove = (group) => {
    list.clear();
    undo.later(group, async () => {
      try {
        for (const c of group) await request(`/api/contracts/${c.id}/`, { method: "DELETE" });
        setError("");
      } catch (e) {
        setError(e.message);
      }
      reload();
    }, group.length === 1 ? `Contractul „${group[0].name}” a fost șters.` : `${group.length} contracte au fost șterse.`);
  };
  const list = useRowList({
    rows: table.rows,
    name: "contracts",
    title: "Contracte",
    newLabel: "Contract nou",
    open: edit,
    create: fresh,
    remove,
    copy: (c) => setEditing({ ...BLANK, ...c, id: undefined, is_main: false, closed: false, name: `${c.name} (copie)`, number: "", payment_days: c.payment_days ?? "", signed: "", ends: "", note: c.note ?? "" }),
    extra: (c, group) => (group.length > 1 ? [
      { label: `Închide ${group.filter((row) => !row.closed).length} contracte`, disabled: group.every((row) => row.closed), onSelect: () => each(group.filter((row) => !row.closed), () => ({ closed: true })) },
      { label: `Redeschide ${group.filter((row) => row.closed).length} contracte`, disabled: group.every((row) => !row.closed), onSelect: () => each(group.filter((row) => row.closed), () => ({ closed: false })) },
    ] : [
      { label: "Fișa partenerului", onSelect: () => refs.actions.clientCard({ id: c.partner, name: c.partner_name }) },
      { label: "Fă-l de bază", disabled: c.is_main || c.closed, onSelect: () => patch(c, { is_main: true }) },
      { label: c.closed ? "Redeschide" : "Închide", onSelect: () => patch(c, { closed: !c.closed }) },
    ]),
  });
  const detail = list.chosen.length === 1 ? list.chosen[0] : null;
  return (
    <section className="content full" onKeyDown={list.keys}>
      <div className="tools">
        <div className="toggles">
          {FILTERS.map(([code, title]) => <button key={code} type="button" className="toggle" aria-pressed={filter === code} onClick={() => setFilter(code)}>{title} ({contractsFor(live, code).length})</button>)}
        </div>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută partener, contract sau număr" value={text} onChange={(e) => setText(e.target.value)} />
        <button type="button" className="primary" title="Insert" onClick={fresh}>Contract nou</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {list.bar}
      <div className="list-split">
      <div className="scroll fill row-list" {...list.area}>
        <table>
          <thead>
            <tr>
              <SortHeader name="partner_name" sort={table.sort} onSort={table.toggle}>Partener</SortHeader>
              <SortHeader name="name" sort={table.sort} onSort={table.toggle}>Contract</SortHeader>
              <SortHeader name="number" sort={table.sort} onSort={table.toggle}>Număr</SortHeader>
              <SortHeader name="kind" sort={table.sort} onSort={table.toggle}>Tip</SortHeader>
              <SortHeader name="currency" sort={table.sort} onSort={table.toggle}>Valută</SortHeader>
              <SortHeader name="signed" sort={table.sort} onSort={table.toggle}>Semnat</SortHeader>
              <SortHeader name="ends" sort={table.sort} onSort={table.toggle}>Până la</SortHeader>
              <SortHeader name="payment_days" sort={table.sort} onSort={table.toggle} className="num">Termen plată</SortHeader>
              <SortHeader name="state" sort={table.sort} onSort={table.toggle}>Stare</SortHeader>
              <th className="more-cell" />
            </tr>
          </thead>
          <tbody>
            {table.rows.map((c) => (
              <tr key={c.id} {...list.row(c)}>
                <td><Mark text={c.partner_name} find={text} /></td>
                <td><Mark text={c.name} find={text} />{c.is_main && <span className="tag tiny">de bază</span>}</td>
                <td>
                  <InlineText
                    value={c.number} find={text} maxLength={40} label={`Numărul contractului ${c.name}`} editing={inline === `number-${c.id}`}
                    onStart={() => setInline(`number-${c.id}`)} onCancel={() => setInline(null)}
                    onSave={(number) => { setInline(null); patch(c, { number }); }}
                  />
                </td>
                <td>{kindName(c.kind)}</td>
                <td>{c.currency}</td>
                <td>{day(c.signed)}</td>
                <td>{day(c.ends)}</td>
                <td className="num">
                  <InlineText
                    value={c.payment_days ?? ""} type="number" label={`Termenul de plată al contractului ${c.name}`} editing={inline === `days-${c.id}`}
                    onStart={() => setInline(`days-${c.id}`)} onCancel={() => setInline(null)}
                    onSave={(days) => { setInline(null); patch(c, { payment_days: days === "" ? null : Number(days) }); }}
                  />
                </td>
                <td>{c.closed ? "Închis" : contractWarning(c) ? <span className="state warn">{contractWarning(c)}</span> : "Activ"}</td>
                {list.more(c, c.name)}
              </tr>
            ))}
            {!table.rows.length && (
              <tr><td colSpan={10} className="muted empty-row">
                {live.length ? "Niciun contract în acest filtru." : "Niciun contract."} <button type="button" className="link" onClick={fresh}>Contract nou</button>
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
      {detail && (
        <DetailPane label="Detaliile contractului">
          <h3>{detail.name}</h3>
          <p className="muted">{detail.partner_name}</p>
          <dl>
            <dt>Număr</dt><dd>{detail.number || "—"}</dd>
            <dt>Tip</dt><dd>{kindName(detail.kind)}</dd>
            <dt>Valută</dt><dd>{detail.currency}</dd>
            <dt>Semnat</dt><dd>{day(detail.signed)}</dd>
            <dt>Până la</dt><dd>{day(detail.ends)}</dd>
            <dt>Termen de plată</dt><dd>{detail.payment_days ? `${detail.payment_days} zile` : "—"}</dd>
            <dt>Stare</dt><dd>{detail.state}{detail.is_main ? " · de bază" : ""}</dd>
            {detail.note && <><dt>Notă</dt><dd>{detail.note}</dd></>}
          </dl>
          <div className="detail-actions">
            <button type="button" className="primary" onClick={() => edit(detail)}>Deschide</button>
            <button type="button" onClick={() => refs.actions.clientCard({ id: detail.partner, name: detail.partner_name })}>Fișa partenerului</button>
          </div>
        </DetailPane>
      )}
      </div>
      <footer className="totals"><span>{table.rows.length} contracte</span><span className="muted keys-hint">{list.hint}</span></footer>
      {undo.toast}
      {list.menu}
      {editing && (
        <Dialog
          title={editing.id ? `Contract: ${editing.name}` : "Contract nou"}
          subtitle={editing.id ? editing.partner_name : ""}
          onClose={() => setEditing(null)}
          footer={<><button type="button" onClick={() => setEditing(null)}>Anulează</button><button className="primary" form="contract-form" disabled={!editing.name.trim() || !editing.partner}>Salvează</button></>}
        >
          {editing.error && <p className="error" role="alert">{editing.error}</p>}
          <form id="contract-form" className="grid" onSubmit={save}>
            {!editing.id && (
              <label className="wide">Partener
                <Picker label="Partener" options={partners} value={editing.partner ?? ""} onChange={(id) => setEditing({ ...editing, partner: id ? Number(id) : "" })} />
              </label>
            )}
            <ContractFields value={editing} onChange={setEditing} />
          </form>
        </Dialog>
      )}
    </section>
  );
}
