import React, { useState } from "react";
import { DateInput } from "../../components/DateInput.jsx";
import { useReport } from "../../components/Report.jsx";
import { useList } from "../../hooks/useList.js";
import { shownDate } from "../../lib/dateText.js";
import { money, today } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";

/* Diferențele de curs pe parteneri, la o zi. Doar de citit: nu înregistrează nimic și nu trimite nimic în 1C.
   Pozitiv = pierdere din curs, negativ = câștig. */
export function FxDifferences() {
  const refs = useRefs();
  const [day, setDay] = useState(today());
  const [text, setText] = useState("");
  const { rows: data, error } = useList(`/api/reports/fx-differences/?date=${day}`, refs.version);
  const all = data.rows ?? [];
  const rows = all.filter((row) => row.name.toLowerCase().includes(text.trim().toLowerCase()));
  const loss = all.filter((row) => Number(row.difference) > 0).reduce((sum, row) => sum + Number(row.difference), 0);
  const gain = all.filter((row) => Number(row.difference) < 0).reduce((sum, row) => sum - Number(row.difference), 0);
  const report = useReport({
    name: "fx-differences", title: `Diferențe de curs la ${shownDate(day)}`, rows, find: text, rowKey: (row) => `${row.partner}-${row.currency}`,
    open: (row) => refs.actions.partnerJournal({ id: row.partner, name: row.name }),
    extra: (row) => [
      { label: "Jurnalul partenerului", onSelect: () => refs.actions.partnerJournal({ id: row.partner, name: row.name }) },
      { label: "Fișa partenerului", onSelect: () => refs.actions.clientCard({ id: row.partner, name: row.name }) },
    ],
    empty: all.length ? "Niciun partener nu se potrivește." : "Nicio diferență de curs la această zi.",
    columns: [
      { key: "name", title: "Partener" }, { key: "currency", title: "Valută" },
      { key: "foreign", title: "Sold în valută", num: true, value: (row) => Number(row.foreign), cell: (row) => (row.settled ? <span className="muted">stins</span> : money(row.foreign)) },
      { key: "lei", title: "Sold în lei, din documente", num: true, value: (row) => Number(row.lei) },
      { key: "rate", title: "Curs BNM", num: true, cell: (row) => (row.settled || !row.rate ? "—" : Number(row.rate).toLocaleString("ro-MD", { minimumFractionDigits: 4 })) },
      { key: "now", title: "Valoarea la cursul zilei", num: true, value: (row) => Number(row.now), cell: (row) => (row.settled ? "—" : money(row.now)) },
      {
        key: "difference", title: "Diferență de curs", num: true, total: true, value: (row) => Number(row.difference),
        tone: (row) => (Number(row.difference) > 0 ? "negative" : ""), cell: (row) => <b title={Number(row.difference) > 0 ? "Pierdere din curs" : "Câștig din curs"}>{money(row.difference)}</b>,
      },
    ],
  });
  return (
    <section className="content full" onKeyDown={report.keys}>
      <div className="tools">
        <label className="row">La data<DateInput value={day} max={today()} required onChange={(event) => event.target.value && setDay(event.target.value)} /></label>
        <input type="search" aria-label="Caută" title="Ctrl+F" placeholder="Caută partenerul" value={text} onChange={(e) => setText(e.target.value)} />
        {report.tools}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="alert-cards">
        <div className={`alert-card ${loss ? "slow" : "ok"}`}><span>Pierdere din curs</span><strong>{money(loss)} <small>lei</small></strong></div>
        <div className="alert-card ok"><span>Câștig din curs</span><strong>{money(gain)} <small>lei</small></strong></div>
        <div className="alert-card"><span>Rezultat net</span><strong>{money(gain - loss)} <small>lei</small></strong></div>
      </div>
      {report.view}
      <p className="muted list-foot">
        „Stins” = valuta e plătită integral, iar ce a rămas în lei e diferența dintre cursul facturii și cel al plății. La soldurile deschise, valuta e socotită la cursul BNM al zilei.
        Raportul doar arată: în contabilitate și în 1C nu se înregistrează nimic.
      </p>
      {report.menu}
    </section>
  );
}
