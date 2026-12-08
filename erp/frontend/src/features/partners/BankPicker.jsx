import React, { useEffect, useRef, useState } from "react";
import { Dialog } from "../../components/Dialog.jsx";
import { bankLabel, branchOf, ibanBank, matchBanks } from "./banks.js";

/**
 * Alegerea bancii, ca in 1C: o fereastra cu lista bancilor pe aceleasi coloane (BRANCH, MFO cu contul corespondent,
 * denumirea cu adresa, SWIFT cu ACC) si cautare in toate coloanele. Porneste cautand banca din IBAN-ul contului. Sagetile muta randul, Enter alege.
 */
export function BankPicker({ banks, value, account, onChange }) {
  const [open, setOpen] = useState(false);
  const chosen = banks.find((bank) => bank.id === value) ?? null;
  return (
    <>
      <button type="button" className="bank-field" aria-haspopup="dialog" onClick={() => setOpen(true)} title="Alege banca din listă">
        <span>{bankLabel(chosen) || "Alege banca"}</span>
        <span aria-hidden="true">…</span>
      </button>
      {open && <BankList banks={banks} value={value} hint={ibanBank(account)} onClose={() => setOpen(false)} onPick={(id) => { onChange(id); setOpen(false); }} />}
    </>
  );
}

function BankList({ banks, value, hint, onClose, onPick }) {
  const [text, setText] = useState(hint);
  const rows = matchBanks(banks, text);
  const start = Math.max(0, rows.findIndex((bank) => bank.id === value));
  const [current, setCurrent] = useState(start);
  const body = useRef(null);
  const at = Math.min(current, Math.max(rows.length - 1, 0));

  useEffect(() => {
    body.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [at, text]);

  const onKey = (event) => {
    // Enter alege banca; nu trebuie sa salveze fisa agentului de dedesubt.
    if (event.key === "Enter") { event.preventDefault(); event.stopPropagation(); if (rows[at]) onPick(rows[at].id); }
    else if (event.key === "ArrowDown") { event.preventDefault(); setCurrent(Math.min(at + 1, rows.length - 1)); }
    else if (event.key === "ArrowUp") { event.preventDefault(); setCurrent(Math.max(at - 1, 0)); }
    else if (event.key === "PageDown") { event.preventDefault(); setCurrent(Math.min(at + 10, rows.length - 1)); }
    else if (event.key === "PageUp") { event.preventDefault(); setCurrent(Math.max(at - 10, 0)); }
  };

  return (
    <Dialog
      title="Alege banca"
      subtitle={`${rows.length} din ${banks.length} bănci`}
      size="bank-list"
      onClose={onClose}
      footer={(
        <>
          {value != null && <button type="button" className="link" onClick={() => onPick(null)}>Fără bancă</button>}
          <span className="spacer" />
          <button type="button" onClick={onClose}>Anulează</button>
          {rows[at] && <button type="button" className="primary" onClick={() => onPick(rows[at].id)}>Alege</button>}
        </>
      )}
    >
      <div className="bank-list" onKeyDown={onKey}>
        <input
          data-autofocus type="search" aria-label="Caută banca" placeholder="Caută după BRANCH, MFO, denumire, adresă sau SWIFT"
          value={text} onChange={(e) => { setText(e.target.value); setCurrent(0); }}
        />
        <div className="scroll" ref={body}>
          <table>
            <thead>
              <tr>
                <th>BRANCH</th>
                <th>MFO<br /><span className="muted">Cont corespondent</span></th>
                <th>Denumire<br /><span className="muted">Adresă</span></th>
                <th>SWIFT<br /><span className="muted">ACC</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((bank, index) => (
                <tr
                  key={bank.id} aria-selected={index === at} className={index === at ? "picked" : ""}
                  onClick={() => setCurrent(index)} onDoubleClick={() => onPick(bank.id)}
                >
                  <td>{branchOf(bank) || "—"}</td>
                  <td>{bank.code_1c || "—"}<br /><span className="muted">{bank.corr_account || "\u00a0"}</span></td>
                  <td>{bank.name}<br /><span className="muted">{bank.address || "\u00a0"}</span></td>
                  <td>{bank.swift || "\u00a0"}<br /><span className="muted">{bank.acc || "\u00a0"}</span></td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan="4" className="muted">{banks.length ? `Nicio bancă pentru „${text}”.` : "Lista băncilor vine din 1C la prima citire."}</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </Dialog>
  );
}
