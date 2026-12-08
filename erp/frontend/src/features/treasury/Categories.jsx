import React, { useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { InlineText, useRowList, useUndo } from "../../components/RowList.jsx";
import { SortHeader } from "../../components/SortHeader.jsx";
import { request } from "../../lib/api.js";
import { useRemembered } from "../../lib/listPrefs.js";
import { useSorted } from "../../lib/sort.js";
import { useList } from "../../hooks/useList.js";
import { useRefs } from "../../state/refs.js";

export const KINDS = [["expense", "Cheltuială"], ["income", "Venit"]];
const BLANK = { name: "", kind: "expense" };
const FILTERS = [["", "Toate"], ["expense", "Cheltuieli"], ["income", "Venituri"]];
const free = (row) => !row.used && !row.in_1c;

/** Articolele unui filtru si ale unei cautari. */
export function categoriesFor(rows, kind, text = "") {
  const needle = text.trim().toLowerCase();
  return rows.filter((row) => (!kind || row.kind === kind) && (!needle || row.name.toLowerCase().includes(needle)));
}

/* Articolele de venituri si cheltuieli: se aleg la incasari, plati si in extrasul bancar; pe ele se face bilantul lunar. */
export function Categories() {
  const refs = useRefs();
  const { rows, error, setError, reload } = useList("/api/categories/", refs.version);
  const [editing, setEditing] = useState(null);
  const [merging, setMerging] = useState(null);
  const [renaming, setRenaming] = useState(null);
  const [kind, setKind] = useRemembered("categories", "kind", "");
  const [text, setText] = useRemembered("categories", "search", "");
  const undo = useUndo();
  const live = rows.filter((row) => !undo.hidden.has(row.id));
  const table = useSorted(categoriesFor(live, kind, text), "name", undefined, "categories");
  const done = () => { reload(); refs.bump(); };
  const attempt = async (work) => {
    try {
      await work();
      setError("");
    } catch (e) {
      setError(e.message);
    }
    done();
  };
  const save = async (event) => {
    event.preventDefault();
    try {
      const { id, name, kind: chosen } = editing;
      const saved = await request(id ? `/api/categories/${id}/` : "/api/categories/", { method: id ? "PATCH" : "POST", body: { name: name.trim(), kind: chosen } });
      setEditing(null);
      setError("");
      done();
      list.select(saved.id);
    } catch (e) {
      setEditing({ ...editing, error: e.message });
    }
  };
  const merge = async (event) => {
    event.preventDefault();
    try {
      await request(`/api/categories/${merging.row.id}/merge/`, { method: "POST", body: { into: Number(merging.into) } });
      setMerging(null);
      setError("");
      done();
      list.select(Number(merging.into));
    } catch (e) {
      setMerging({ ...merging, error: e.message });
    }
  };
  const remove = (group) => {
    list.clear();
    undo.later(group, () => attempt(async () => { for (const row of group) await request(`/api/categories/${row.id}/`, { method: "DELETE" }); }),
      group.length === 1 ? `„${group[0].name}” a fost șters.` : `${group.length} articole au fost șterse.`);
  };
  const fresh = () => setEditing({ ...BLANK, kind: kind || "expense" });
  const list = useRowList({
    rows: table.rows,
    name: "categories",
    title: "Articole de venituri și cheltuieli",
    newLabel: "Articol nou",
    open: (row) => setEditing({ id: row.id, name: row.name, kind: row.kind }),
    create: fresh,
    copy: (row) => setEditing({ name: `${row.name} (copie)`, kind: row.kind }),
    rename: (row) => setRenaming(row.id),
    remove,
    canRemove: free,
    extra: (row, group) => (group.length > 1 ? [] : [
      { label: row.kind === "income" ? "Fă-l cheltuială" : "Fă-l venit", onSelect: () => attempt(() => request(`/api/categories/${row.id}/`, { method: "PATCH", body: { kind: row.kind === "income" ? "expense" : "income" } })) },
      { label: "Unește în alt articol…", disabled: row.in_1c, onSelect: () => setMerging({ row, into: "" }) },
    ]),
  });
  const others = merging ? live.filter((row) => row.kind === merging.row.kind && row.id !== merging.row.id) : [];
  return (
    <section className="content full" onKeyDown={list.keys}>
      <div className="tools">
        <div className="toggles">
          {FILTERS.map(([code, title]) => (
            <button key={code} type="button" className="toggle" aria-pressed={kind === code} onClick={() => setKind(code)}>{title} ({categoriesFor(live, code).length})</button>
          ))}
        </div>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută articol" value={text} onChange={(e) => setText(e.target.value)} />
        <button type="button" className="primary" title="Insert" onClick={fresh}>Articol nou</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {list.bar}
      <div className="scroll fill row-list" {...list.area}>
        <table>
          <thead>
            <tr>
              <SortHeader name="name" sort={table.sort} onSort={table.toggle}>Denumire</SortHeader>
              <SortHeader name="kind" sort={table.sort} onSort={table.toggle}>Tip</SortHeader>
              <SortHeader name="used" sort={table.sort} onSort={table.toggle} className="num">Documente</SortHeader>
              <th>1C</th>
              <th className="more-cell" />
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => (
              <tr key={row.id} {...list.row(row)}>
                <td>
                  <InlineText
                    value={row.name} find={text} label={`Denumirea articolului ${row.name}`} editing={renaming === row.id}
                    onStart={() => setRenaming(row.id)} onCancel={() => setRenaming(null)}
                    onSave={(name) => { setRenaming(null); attempt(() => request(`/api/categories/${row.id}/`, { method: "PATCH", body: { name } })); }}
                  />
                </td>
                <td>{KINDS.find(([code]) => code === row.kind)?.[1]}</td>
                <td className="num">{row.used || "—"}</td>
                <td>{row.in_1c ? <span className="tag sync">în 1C</span> : <span className="muted">—</span>}</td>
                {list.more(row, row.name)}
              </tr>
            ))}
            {!table.rows.length && (
              <tr><td colSpan={5} className="muted empty-row">
                {live.length ? "Nimic pentru căutarea aceasta." : <>Niciun articol. <button type="button" className="link" onClick={fresh}>Articol nou</button></>}
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
      <footer className="totals"><span>{table.rows.length} articole</span><span className="muted keys-hint">{list.hint}</span></footer>
      {undo.toast}
      {list.menu}
      {editing && (
        <Dialog
          title={editing.id ? `Articol: ${editing.name}` : "Articol nou"}
          size="small"
          dirty={Boolean(editing.name)}
          onClose={() => setEditing(null)}
          footer={<><button type="button" onClick={() => setEditing(null)}>Anulează</button><button className="primary" form="category-form" disabled={!editing.name.trim()}>Salvează</button></>}
        >
          {editing.error && <p className="error" role="alert">{editing.error}</p>}
          <form id="category-form" className="stack" onSubmit={save}>
            <label>Denumire<input data-autofocus maxLength={100} value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} /></label>
            <label>Tip
              <select value={editing.kind} onChange={(e) => setEditing({ ...editing, kind: e.target.value })}>
                {KINDS.map(([code, title]) => <option key={code} value={code}>{title}</option>)}
              </select>
            </label>
          </form>
        </Dialog>
      )}
      {merging && (
        <Dialog
          title={`Unește „${merging.row.name}”`}
          subtitle={merging.row.used ? `${merging.row.used} documente trec la articolul ales.` : ""}
          size="small"
          onClose={() => setMerging(null)}
          footer={<><button type="button" onClick={() => setMerging(null)}>Anulează</button><button className="primary" form="merge-form" disabled={!merging.into}>Unește</button></>}
        >
          {merging.error && <p className="error" role="alert">{merging.error}</p>}
          <form id="merge-form" className="stack" onSubmit={merge}>
            <label>Articolul păstrat
              <select data-autofocus value={merging.into} onChange={(e) => setMerging({ ...merging, into: e.target.value })}>
                <option value="">Alege…</option>
                {others.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}
              </select>
            </label>
          </form>
        </Dialog>
      )}
    </section>
  );
}
