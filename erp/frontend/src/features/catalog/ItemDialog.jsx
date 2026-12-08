import React, { useEffect, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { confirmAction } from "../../components/Confirm.jsx";
import { request } from "../../lib/api.js";
import { BLANK_PARTNER, PartnerFields } from "./PartnerFields.jsx";
import { BLANK_PRODUCT, ProductFields, productDefaults, useProductLists } from "./ProductFields.jsx";

/* Campurile calculate de server: nu se trimit inapoi la salvare. */
export const READ_ONLY = ["id", "in_1c", "balance", "stock", "avg_cost", "stock_by_warehouse", "role", "sync", "sync_message", "code_1c", "onec_qty", "onec_cost_vat", "onec_value",
  "used_as", "fiscal_issue", "onec_receivable", "onec_payable",
  "reserved", "available", "last_move", "last_in_date", "last_in_price", "last_in_vendor", "last_in_account"];

export function cleanRow(row) {
  const form = { ...row, credit_limit: row.credit_limit ?? "" };
  READ_ONLY.forEach((field) => delete form[field]);
  return form;
}

const META = {
  products: { url: "/api/products/", one: "Produs", the: "Produsul" },
  partners: { url: "/api/partners/", one: "Agent", the: "Agentul" },
};

/**
 * Fisa unui produs sau a unui agent, deschisa peste fereastra de alegere dintr-un document: aceleasi campuri ca in
 * nomenclator. row = randul de modificat; fara el se creeaza unul nou, in grupa data, pornind de la „initial”.
 */
export function ItemDialog({ kind, row = null, group = null, others = [], endpoint = "", note = "", initial = null, onClose, onSaved }) {
  const meta = META[kind];
  const isProducts = kind === "products";
  const lists = useProductLists();
  // initial: valori de pornire pentru o fisa noua, de exemplu denumirea si TVA luate dintr-o factura primita.
  const [form, setForm] = useState(() => (row ? cleanRow(row) : { ...(isProducts ? BLANK_PRODUCT : BLANK_PARTNER), group, ...(initial ?? {}) }));
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const change = (next) => { setForm(next); setDirty(true); };

  // Produsul nou porneste cu valorile din 1C (buc, TVA, Lei) si cu urmatorul cod liber.
  const ready = lists.units.length + lists.vatRates.length + lists.currencies.length > 0;
  useEffect(() => {
    if (!isProducts || row || !ready) return;
    const defaults = productDefaults(lists);
    const asked = initial?.vat_rate == null ? null : lists.vatRates.find((item) => Number(item.rate) === Number(initial.vat_rate));
    setForm((f) => ({ ...f, unit: f.unit || defaults.unit, vat: f.vat ?? asked?.id ?? defaults.vat, currency: f.currency ?? defaults.currency }));
    request("/api/product-code/").then((next) => setForm((f) => (f.code ? f : { ...f, code: next.code }))).catch(() => {});
  }, [isProducts, row, ready]);

  const save = async (event) => {
    event.preventDefault();
    event.stopPropagation();
    setError("");
    if (row?.in_1c && !(await confirmAction({
      title: "Salvezi modificările?", message: `${meta.the} este în 1C. Modificările pleacă și acolo la următoarea sincronizare.`, confirm: "Salvează",
    }))) return;
    const body = { ...form };
    if (!isProducts) {
      body.credit_limit = body.credit_limit === "" ? null : body.credit_limit;
      delete body.kindTouched;
      delete body.iban;
    }
    try {
      // endpoint: adresa pe care salveaza ecranul de numarare (depozitarul nu are acces la nomenclatorul obisnuit).
      const url = endpoint || meta.url;
      onSaved(await request(row ? `${url}${row.id}/` : url, { method: row && !endpoint ? "PATCH" : "POST", body }));
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <Dialog
      title={row ? `${row.code ? `${row.code} · ` : ""}${row.name}` : `${meta.one} nou`} onClose={onClose} dirty={dirty}
      footer={<><span className="spacer" /><button type="button" onClick={onClose}>Anulează</button><button className="primary" form="item-form">Salvează</button></>}
    >
      {note && <p className="notice" role="note">{note}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <form id="item-form" className="grid" onSubmit={save}>
        {isProducts
          ? <ProductFields form={form} setForm={change} lists={lists} />
          : <PartnerFields form={form} setForm={change} setError={setError} code1c={row?.code_1c ?? ""} partnerId={row?.id ?? null} others={others} />}
      </form>
    </Dialog>
  );
}
