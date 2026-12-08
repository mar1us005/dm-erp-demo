import React from "react";
import { dayOrDash as day } from "../../lib/dateText.js";

const MARK = { done: "✓", now: "•", wait: "", error: "!" };
const SAID = { done: "făcut", now: "urmează", wait: "așteaptă", error: "oprit" };

const known = (count) => (count === 1 ? "Un lucru de știut" : `${count} lucruri de știut`);

/* Drumul documentului pana in 1C, ca banda sub titlu: treptele pe un rand, dedesubt ce opreste trimiterea.
   Ce merita doar stiut sta strans, ca banda sa nu ia locul randurilor. */
export function InvoiceFlow({ flow, label = "Drumul facturii" }) {
  const steps = flow?.steps ?? [];
  if (!steps.length) return null;
  const checks = flow.checks ?? [];
  const stops = checks.filter((row) => row.level === "stop");
  const notes = checks.filter((row) => row.level !== "stop");
  return (
    <div className="invoice-flow" role="group" aria-label={label}>
      <ol>
        {steps.map((step) => (
          <li key={step.key} className={step.state}>
            <span className="mark" aria-hidden="true">{MARK[step.state]}</span>
            <span className="title">{step.title}<span className="sr-only">: {SAID[step.state]}</span></span>
            {step.note && <span className="note" title={step.note}>{step.note}</span>}
          </li>
        ))}
      </ol>
      {stops.length > 0 && (
        <ul className="flow-checks" aria-label="Ce oprește trimiterea în 1C">
          {stops.map((row, index) => <li key={index} className="stop">{row.text}</li>)}
        </ul>
      )}
      {notes.length > 0 && (
        <details className="flow-more">
          <summary>{stops.length ? `Încă ${known(notes.length).toLowerCase()}` : `${known(notes.length)} înainte de 1C`}</summary>
          <ul className="flow-checks" aria-label="De știut înainte de 1C">
            {notes.map((row, index) => <li key={index}>{row.text}</li>)}
          </ul>
        </details>
      )}
    </div>
  );
}

/* Fila „Document”: ce pleaca in 1C pe langa randuri. Sunt valori fixe, aceleasi la fiecare factura; nu se scriu de mana. */
export function OnecSummary({ summary }) {
  if (!summary) return null;
  const value = (text, missing) => (text ? text : <span className="muted">{missing}</span>);
  return (
    <fieldset className="detail-group">
      <legend>În 1C pleacă</legend>
      <dl className="facts wide">
        <dt>Data livrării</dt><dd>{day(summary.delivery_date)}</dd>
        <dt>Descriere livrare</dt><dd>{value(summary.description, "necompletată")}</dd>
        <dt>Încărcare</dt><dd>{value(summary.loading, "necompletată în valorile implicite")}</dd>
        <dt>Descărcare</dt><dd>{value(summary.unloading, "adresa clientului din 1C")}</dd>
        <dt>Transportator</dt><dd>{value(summary.carrier, "neales")}</dd>
        <dt>A predat marfa</dt><dd>{value(summary.handed_by, "neales")}</dd>
      </dl>
      <p className="muted wide">Seria, numărul și data vin din e-Factura. Valorile de mai sus sunt aceleași la fiecare factură și se schimbă din Sincronizare 1C.</p>
    </fieldset>
  );
}
