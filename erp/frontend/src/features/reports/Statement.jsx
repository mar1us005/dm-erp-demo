import React, { useEffect, useState } from "react";
import { Picker } from "../../components/Picker.jsx";
import { usePeriod, useReport } from "../../components/Report.jsx";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";

/** Fisa de decontari. Cu partnerId (din pagina partenerului) porneste direct pe el, fara alegere. */
export function Statement({ subject, partnerId }) {
  const refs = useRefs();
  const isPartner = subject === "partners";
  const options = isPartner ? refs.partners : refs.moneyAccounts;
  const period = usePeriod(`statement-${subject}`, "quarter");
  const { from, to } = period;
  const [selected, setSelected] = useState(partnerId ?? "");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const url = isPartner ? "/api/partners" : "/api/money-accounts";
  const generate = async (event) => {
    event?.preventDefault();
    try {
      setData(await request(`${url}/${selected}/statement/?date_from=${from}&date_to=${to}`));
      setError("");
    } catch (e) {
      setError(e.message);
    }
  };
  // Fisa se reface singura cand se schimba partenerul sau perioada.
  useEffect(() => { if (selected) generate(); else setData(null); }, [selected, from, to]);
  const chosen = options.find((o) => String(o.id) === String(selected))?.name ?? "";
  const side = (key, title) => ({ key, title, num: true, total: true, value: (row) => Number(row[key]), format: (value) => (value ? money(value) : "") });
  const report = useReport({
    name: `statement-${subject}`, title: `${isPartner ? "Fișă partener" : "Fișă cont"}: ${chosen}, ${from} până la ${to}`,
    rows: data?.rows ?? [], rowKey: (row, index) => `${row.document}-${index}`,
    open: (row) => refs.openDocument(row.doc_type, row.document),
    empty: selected ? "Nu există mișcări în această perioadă." : isPartner ? "Alege partenerul." : "Alege contul sau casa.",
    columns: [
      { key: "date", title: "Data" }, { key: "title", title: "Document" }, { key: "number", title: "Nr." },
      { key: "partner", title: "Partener", hide: isPartner },
      side("debit", isPartner ? "Debit" : "Intrare"), side("credit", isPartner ? "Credit" : "Ieșire"),
      { key: "balance", title: "Sold", num: true, value: (row) => Number(row.balance) },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        {!partnerId && (isPartner ? (
          <div className="journal-partner">
            <Picker label="Partener" value={selected} placeholder="Alege partenerul" onChange={(value) => setSelected(value ?? "")} options={options.map((o) => ({ value: o.id, label: o.name, hint: o.fiscal_code }))} />
          </div>
        ) : (
          <select aria-label="Cont sau casă" value={selected} onChange={(e) => setSelected(e.target.value)}>
            <option value="">Alege contul sau casa</option>
            {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </select>
        ))}
        {period.bar}
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {report.view}
      <footer className="totals">
        <span>Sold inițial {money(data?.opening ?? 0)}</span><span>Sold final <b>{money(data?.closing ?? 0)}</b></span>
        <span className="muted keys-hint">{report.hint}</span>
      </footer>
      {report.menu}
    </section>
  );
}
