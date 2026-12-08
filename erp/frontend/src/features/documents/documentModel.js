/* Ce nu tine de ecranul documentului: felurile de documente, randul gol, cum pleaca un rand la server, intrebarile
   din bara de jos. Fara React, ca sa poata fi testat. */
import { parseSerials } from "../../lib/format.js";
import { costsBody } from "./serialCosts.js";

/* Valutele unui cont sau ale unei case; contul vechi, fara valute, e in lei. */
export const accountCurrencies = (account) => (account?.currencies?.length ? account.currencies : ["MDL"]);

/* Documentele de marfa pornesc fara randuri: produsele se adauga din nomenclator. */
export const STARTS_EMPTY = ["inventory", "revaluation", "receipt", "invoice", "offer", "proforma", "reservation"];
/* Documentele de marfa care pot fi in valuta. */
export const IN_CURRENCY = ["receipt", "vendor_return", "offer", "proforma", "reservation", "invoice", "client_return"];
/* Intrarea si factura trec pe la depozit, pentru scanarea seriilor, inainte de inregistrare. */
export const FLOW_TYPES = ["receipt", "invoice"];

export const BLANK_LINE = { product: "", qty: "1", price: "0", vat_rate: "20", serials: "", costs: {}, account: "", discount: "", note: "", places: "", warranty_months: "", expiry_date: "", new_sale_price: "", list_price: "" };
export const text = (value) => (value === null || value === undefined ? "" : String(value));
export const plain = (value) => (value === null || value === undefined || value === "" ? "" : String(Number(value)));
/* Campurile goale pleaca la server ca „fara valoare”, nu ca text gol. */
/* Costurile pe serii pleaca pereche cu seriile (serial_costs); „costMode” e doar starea butonului din panou si nu
   ajunge la server (serverul ignora campurile necunoscute). */
export const lineBody = ({ costs, ...l }) => ({
  ...l, serial_costs: costsBody(l.serials, costs), book_qty: l.book_qty === "" || l.book_qty === undefined ? null : l.book_qty, serials: parseSerials(l.serials),
  discount: l.discount === "" || l.discount === undefined ? "0" : l.discount, note: l.note ?? "",
  places: l.places === "" || l.places === undefined ? null : l.places, warranty_months: l.warranty_months === "" || l.warranty_months === undefined ? null : l.warranty_months,
  expiry_date: l.expiry_date || null, new_sale_price: l.new_sale_price === "" || l.new_sale_price === undefined ? null : l.new_sale_price,
  list_price: l.list_price === "" || l.list_price === undefined ? null : l.list_price,
});

export const ASK = {
  percent: "Preț = cost + profit în %", plus: "Preț = cost + sumă în lei", discount: "Reducere pe tot documentul, %",
  "discount-many": "Reducere pe rândurile alese, %", template: "Salvează ca șablon", paste: "Lipește rânduri din Excel",
};
