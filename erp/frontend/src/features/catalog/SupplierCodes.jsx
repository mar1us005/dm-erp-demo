import React, { useMemo, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { Picker } from "../../components/Picker.jsx";
import { DetailPane, Mark, useRowList, useUndo } from "../../components/RowList.jsx";
import { useRemembered } from "../../lib/listPrefs.js";
import { SortHeader } from "../../components/SortHeader.jsx";
import { useList } from "../../hooks/useList.js";
import { request } from "../../lib/api.js";
import { useSorted } from "../../lib/sort.js";
import { canSee } from "../../layout/menus.js";
import { useRefs } from "../../state/refs.js";

/* Codurile produselor la furnizori, invatate din facturile e-Factura primite. Gresit legat → schimbi produsul sau stergi legatura. */
export function SupplierCodes() {
  const refs = useRefs();
  const { rows, error, setError, reload } = useList("/api/supplier-products/", refs.version);
  const [text, setText] = useRemembered("supplierCodes", "search", "");
  const undo = useUndo();
  const [editing, setEditing] = useState(null);
  const editable = canSee(refs.me, "products") && refs.me?.areas?.includes("products");
  const products = useMemo(() => refs.products.map((p) => ({ value: p.id, label: p.name, hint: p.code })), [refs.products]);
  const needle = text.trim().toLowerCase();
  const live = rows.filter((row) => !undo.hidden.has(row.id));
  const vendors = useMemo(() => refs.partners.map((p) => ({ value: p.id, label: p.name, hint: p.fiscal_code })), [refs.partners]);
  const [onlyDoubtful, setOnlyDoubtful] = useState(false);
  const doubtful = live.filter((row) => row.doubtful).length;
  const scoped = onlyDoubtful ? live.filter((row) => row.doubtful) : live;
  const filtered = needle ? scoped.filter((row) => `${row.partner_name} ${row.code} ${row.name} ${row.product_code} ${row.product_name}`.toLowerCase().includes(needle)) : scoped;
  const table = useSorted(filtered, "partner_name", undefined, "supplierCodes");
  const save = async (event) => {
    event.preventDefault();
    try {
      const { row, product, partner, code, name } = editing;
      const saved = row
        ? await request(`/api/supplier-products/${row.id}/`, { method: "PATCH", body: { product } })
        : await request("/api/supplier-products/", { method: "POST", body: { partner, product, code, name } });
      setEditing(null);
      setError("");
      reload();
      list.select(saved.id);
    } catch (e) {
      setEditing({ ...editing, error: e.message });
    }
  };
  const remove = (group) => {
    list.clear();
    undo.later(group, async () => {
      try {
        for (const item of group) await request(`/api/supplier-products/${item.id}/`, { method: "DELETE" });
        setError("");
      } catch (e) {
        setError(e.message);
      }
      reload();
    }, group.length === 1 ? `Legătura „${group[0].name}” a fost ștearsă.` : `${group.length} legături au fost șterse.`);
  };
  const fresh = () => setEditing({ row: null, partner: "", product: null, code: "", name: "" });
  const blankFrom = (row) => setEditing({ row: null, partner: row.partner, product: row.product, code: "", name: "" });
  const card = (row) => refs.actions.productCard({ id: row.product, name: row.product_name });
  const list = useRowList({
    rows: table.rows,
    name: "supplierCodes",
    title: "Coduri de furnizor",
    newLabel: "Legătură nouă",
    create: editable ? fresh : undefined,
    copy: editable ? blankFrom : undefined,
    open: editable ? (row) => setEditing({ row, product: row.product }) : card,
    remove: editable ? remove : undefined,
    extra: (row, group) => (group.length > 1 ? [] : [
      { label: "Fișa produsului", onSelect: () => card(row) },
      { label: "Fișa furnizorului", onSelect: () => refs.actions.clientCard({ id: row.partner, name: row.partner_name }) },
    ]),
  });
  const detail = list.chosen.length === 1 ? list.chosen[0] : null;
  return (
    <section className="content full" onKeyDown={list.keys}>
      <div className="tools">
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută furnizor, cod sau produs" value={text} onChange={(e) => setText(e.target.value)} />
        {editable && <button type="button" className="primary" title="Insert" onClick={fresh}>Legătură nouă</button>}
        {(doubtful > 0 || onlyDoubtful) && (
          <button type="button" className="toggle" aria-pressed={onlyDoubtful} onClick={() => setOnlyDoubtful(!onlyDoubtful)} title="Legături în care denumirea furnizorului și produsul nostru nu au niciun cuvânt în comun">
            De verificat · {doubtful}
          </button>
        )}
      </div>
      {doubtful > 0 && !onlyDoubtful && <p className="notice">{doubtful === 1 ? "O legătură pare greșită" : `${doubtful} legături par greșite`}: denumirea furnizorului nu seamănă cu produsul nostru. Până le verifici, facturile primite doar le propun, nu le iau de bune.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {list.bar}
      <div className="list-split">
      <div className="scroll fill row-list" {...list.area}>
        <table>
          <thead>
            <tr>
              <SortHeader name="partner_name" sort={table.sort} onSort={table.toggle}>Furnizor</SortHeader>
              <SortHeader name="code" sort={table.sort} onSort={table.toggle}>Cod la furnizor</SortHeader>
              <SortHeader name="name" sort={table.sort} onSort={table.toggle}>Denumire la furnizor</SortHeader>
              <SortHeader name="product_code" sort={table.sort} onSort={table.toggle}>Cod DM</SortHeader>
              <SortHeader name="product_name" sort={table.sort} onSort={table.toggle}>Produs în DM</SortHeader>
              <th className="more-cell" />
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => (
              <tr key={row.id} {...list.row(row)}>
                <td><Mark text={row.partner_name} find={text} /></td><td>{row.code ? <Mark text={row.code} find={text} /> : "—"}</td>
                <td><Mark text={row.name} find={text} /></td><td><Mark text={row.product_code} find={text} /></td><td><Mark text={row.product_name} find={text} />{row.doubtful && <span className="tag warn" title="Denumirea furnizorului nu seamănă cu produsul: schimbă produsul sau șterge legătura">de verificat</span>}</td>
                {list.more(row, row.name)}
              </tr>
            ))}
            {!table.rows.length && <tr><td colSpan={6} className="muted empty-row">{live.length ? "Nimic pentru căutarea aceasta." : <>Nicio legătură. {editable && <button type="button" className="link" onClick={fresh}>Legătură nouă</button>}</>}</td></tr>}
          </tbody>
        </table>
      </div>
      {detail && (
        <DetailPane label="Detaliile legăturii">
          <h3>{detail.product_name}</h3>
          <p className="muted">{detail.product_code}</p>
          <dl>
            <dt>Furnizor</dt><dd>{detail.partner_name}</dd>
            <dt>Cod la furnizor</dt><dd>{detail.code || "—"}</dd>
            <dt>Denumire la furnizor</dt><dd>{detail.name}</dd>
          </dl>
          <div className="detail-actions">
            {editable && <button type="button" className="primary" onClick={() => setEditing({ row: detail, product: detail.product })}>Schimbă produsul</button>}
            <button type="button" onClick={() => card(detail)}>Fișa produsului</button>
          </div>
        </DetailPane>
      )}
      </div>
      <footer className="totals"><span>{table.rows.length} legături</span><span className="muted keys-hint">{list.hint}</span></footer>
      {undo.toast}
      {list.menu}
      {editing && (
        <Dialog
          title={editing.row ? "Schimbă produsul" : "Legătură nouă"}
          subtitle={editing.row ? `${editing.row.partner_name}: ${editing.row.code ? `${editing.row.code} · ` : ""}${editing.row.name}` : ""}
          size="small"
          dirty={editing.row ? editing.product !== editing.row.product : Boolean(editing.name)}
          onClose={() => setEditing(null)}
          footer={<><button type="button" onClick={() => setEditing(null)}>Anulează</button><button className="primary" form="supplier-form" disabled={!editing.product || (!editing.row && (!editing.partner || !editing.name.trim()))}>Salvează</button></>}
        >
          {editing.error && <p className="error" role="alert">{editing.error}</p>}
          <form id="supplier-form" className="stack" onSubmit={save}>
            {!editing.row && (
              <>
                <label>Furnizor
                  <Picker label="Furnizor" options={vendors} value={editing.partner ?? ""} onChange={(id) => setEditing({ ...editing, partner: id ? Number(id) : "" })} />
                </label>
                <label>Cod la furnizor<input maxLength={60} value={editing.code} onChange={(e) => setEditing({ ...editing, code: e.target.value })} /></label>
                <label>Denumire la furnizor<input maxLength={250} value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} /></label>
              </>
            )}
            <label>Produsul din DM
              <Picker label="Produs" options={products} value={editing.product ?? ""} onChange={(id) => setEditing({ ...editing, product: id ? Number(id) : null })} />
            </label>
          </form>
        </Dialog>
      )}
    </section>
  );
}
