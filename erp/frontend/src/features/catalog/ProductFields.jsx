import { TwinNote } from "../../components/TwinNote.jsx";
import { twins } from "../../lib/twins.js";
import { useRefs } from "../../state/refs.js";
import React from "react";
import { useList } from "../../hooks/useList.js";
import { groupPaths } from "../documents/lines.js";

export const BLANK_PRODUCT = {
  code: "", name: "", kind: "goods", unit: "", vat: null, vat_rate: "20", currency: null, tracks_serials: true, warranty_months: 24,
};

export const WARRANTY_CHOICES = [6, 12, 24, 36];

/** Valorile implicite ca in 1C: unitatea buc, TVA cu codul 1, valuta Lei. */
export function productDefaults(lists) {
  const unit = lists.units.find((u) => ["buc", "шт", "шт."].includes(u.name.toLowerCase())) ?? lists.units[0];
  const vat = lists.vatRates.find((v) => v.code === "1") ?? lists.vatRates[0];
  const currency = lists.currencies.find((c) => ["lei", "mdl", "лей"].includes(c.name.toLowerCase())) ?? lists.currencies[0];
  return { unit: unit?.name ?? "buc", vat: vat?.id ?? null, currency: currency?.id ?? null };
}

/** Textul din campul de garantie: "*" sau gol = fara garantie, altfel numarul de luni. */
export function parseWarranty(text) {
  const value = text.trim().replace(/^\*(?=\d)/, "");
  if (value === "" || value === "*") return null;
  return /^\d{1,3}$/.test(value) ? Number(value) : undefined;
}

export function useProductLists() {
  const units = useList("/api/units/");
  const vatRates = useList("/api/vat-rates/");
  const currencies = useList("/api/currencies/");
  const groups = useList("/api/product-groups/");
  return { units: units.rows, vatRates: vatRates.rows, currencies: currencies.rows, groups: groups.rows };
}

const toId = (value) => (value === "" ? null : Number(value));

/** Campurile produsului. Ce cere 1C: cod, tip, denumire, U.M., TVA. Seriile si garantia raman doar in DM. */
export function ProductFields({ form, setForm, lists }) {
  const allProducts = useRefs()?.products ?? [];
  const set = (field, parse = (v) => v) => (e) => setForm({ ...form, [field]: parse(e.target.value) });
  const setKind = (e) => {
    const service = e.target.value === "service";
    setForm({ ...form, kind: e.target.value, tracks_serials: !service, warranty_months: service ? null : (form.warranty_months ?? 24) });
  };
  const typeWarranty = (e) => {
    const value = parseWarranty(e.target.value);
    if (value !== undefined) setForm({ ...form, warranty_months: value });
  };
  const fromOneC = lists.units.length > 0;
  return (
    <>
      <label>Cod<input value={form.code} onChange={set("code")} placeholder="automat" /></label>
      <label>Tip
        <select value={form.kind} onChange={setKind}>
          <option value="goods">Produs (товар)</option>
          <option value="service">Serviciu (услуга)</option>
        </select>
      </label>
      <label className="wide">Denumire<input data-autofocus value={form.name} onChange={set("name")} required /></label>
      <TwinNote rows={twins(form.name, allProducts, (row) => row.code === form.code)} what="un produs" />
      <label className="wide">Grupă
        <select value={form.group ?? ""} onChange={set("group", toId)}>
          <option value="">Fără grupă</option>
          {groupPaths(lists.groups ?? []).map((group) => <option key={group.id} value={group.id}>{group.label}</option>)}
        </select>
      </label>
      {fromOneC ? (
        <>
          <label>Unitate de măsură
            <select value={form.unit} onChange={set("unit")}>
              {!lists.units.some((u) => u.name === form.unit) && <option value={form.unit}>{form.unit || "—"}</option>}
              {lists.units.map((u) => <option key={u.id} value={u.name}>{u.name}</option>)}
            </select>
          </label>
          <label>TVA
            <select value={form.vat ?? ""} onChange={set("vat", toId)}>
              {form.vat == null && <option value="">{Number(form.vat_rate)}%</option>}
              {lists.vatRates.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select>
          </label>
        </>
      ) : (
        <>
          <label>Unitate de măsură<input value={form.unit} onChange={set("unit")} placeholder="buc" /></label>
          <label>TVA %<input type="number" step="0.01" min="0" value={form.vat_rate} onChange={set("vat_rate")} /></label>
        </>
      )}
      <div className="wide field-row">
        <div className="field-block">
          <span className="field-title">Garanție</span>
          <div className="warranty">
            <input
              aria-label="Garanție în luni"
              inputMode="numeric"
              value={form.warranty_months ?? "*"}
              onChange={typeWarranty}
              onFocus={(e) => e.target.select()}
            />
            <span className="muted">{form.warranty_months == null ? "fără garanție" : "luni"}</span>
            <div className="chips" role="group" aria-label="Garanție rapidă">
              {WARRANTY_CHOICES.map((months) => (
                <button key={months} type="button" className={form.warranty_months === months ? "chip on" : "chip"} onClick={() => setForm({ ...form, warranty_months: months })}>{months}</button>
              ))}
              <button type="button" className={form.warranty_months == null ? "chip on" : "chip"} onClick={() => setForm({ ...form, warranty_months: null })}>Fără</button>
            </div>
          </div>
        </div>
        <label className="switch">
          <input type="checkbox" role="switch" checked={form.tracks_serials} onChange={(e) => setForm({ ...form, tracks_serials: e.target.checked })} />
          <span className="track" aria-hidden="true"><span className="thumb" /></span>
          <span>Evidență pe serii</span>
        </label>
      </div>
      {form.kind !== "service" && (
        <label>Stoc minim
          <input
            type="number" min="0" step="any" placeholder="fără control"
            value={form.min_stock ?? ""}
            onChange={(e) => setForm({ ...form, min_stock: e.target.value === "" ? null : e.target.value })}
          />
        </label>
      )}
    </>
  );
}
