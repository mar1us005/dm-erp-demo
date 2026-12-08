import React, { useCallback, useEffect, useState } from "react";
import { request } from "../../lib/api.js";
import { money } from "../../lib/format.js";
import { useRefs } from "../../state/refs.js";

const isCard = (account) => Boolean(account.card_pan) || account.bank_group === "Card";
const ibanGroups = (iban) => (iban || "").replace(/(.{4})/g, "$1 ").trim();
const GROUPS = [
  ["current", "Conturi curente", (a) => a.kind === "bank" && !isCard(a)],
  ["cards", "Conturi de card", (a) => a.kind === "bank" && isCard(a)],
  ["cash", "Casa", (a) => a.kind === "cash"],
];

function AccountCard({ account, bank }) {
  const currency = account.currency_list?.[0] ?? account.currencies?.[0] ?? "MDL";
  const dm = account.balances ?? {};
  const difference = bank?.difference !== null && bank?.difference !== undefined ? Number(bank.difference) : null;
  return (
    <article className={account.is_default ? "account-card main" : "account-card"}>
      <header>
        <span className={`currency-badge c-${(account.kind === "cash" ? "multi" : currency).toLowerCase()}`}>{account.kind === "cash" ? "∑" : currency}</span>
        <div>
          <strong>{account.name}</strong>
          <div className="muted small">
            {account.kind === "cash" ? (account.currencies?.length ? account.currencies.join(" · ") : "MDL") : ibanGroups(account.iban) || `cont ${account.bank_ref}`}
            {isCard(account) && account.card_pan && <> · card ··{account.card_pan.split(",").join(", ··")}</>}
          </div>
        </div>
        {account.is_default && <span className="state ok">principal</span>}
      </header>
      {account.kind === "cash" ? (
        <dl>
          {Object.entries(dm).map(([code, value]) => <div key={code}><dt>{code}</dt><dd>{money(value)}</dd></div>)}
        </dl>
      ) : (
        <>
          <div className="account-balance">{money(bank?.bank ? bank.bank.ledger : dm[currency] ?? "0")} <small>{currency}</small></div>
          <div className="muted small">
            {bank?.bank ? <>în bancă · disponibil {money(bank.bank.available)}{Number(bank.bank.blocked) ? ` · blocat ${money(bank.bank.blocked)}` : ""} · în DM {money(dm[currency] ?? "0")}</> : "sold în DM · soldul din bancă se citește la „Actualizează din maib”"}
            {difference !== null && difference !== 0 && <span className="state warn">diferență {money(bank.difference)}</span>}
          </div>
        </>
      )}
    </article>
  );
}

/* Conturile si casa, impartite ca in maib business: conturi curente, conturi de card, casa.
   Soldul din banca se citeste la deschidere. Doar citire: de aici nu pleaca nicio plata. Accesul la banca e in Administrare. */
export function MaibBank() {
  const refs = useRefs();
  const company = refs.companies[0]?.id;
  const [bank, setBank] = useState({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const loadBalances = useCallback(async () => {
    const rows = await request(`/api/bank/maib/balances/?company=${company}`);
    setBank(Object.fromEntries(rows.map((row) => [row.account, row])));
  }, [company]);

  useEffect(() => { if (company) loadBalances().catch(() => {}); }, [company, loadBalances]);

  const refresh = async () => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const rows = await request(`/api/bank/maib/accounts/?company=${company}`);
      const added = rows.filter((row) => row.added).length;
      await loadBalances();
      setNotice(`maib a răspuns: ${rows.length} conturi${added ? `, ${added} adăugate acum în DM` : ", toate sunt deja în DM"}.`);
      refs.bump();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };

  const accounts = refs.moneyAccounts;
  return (
    <section className="content scrolling bank-accounts">
      <header className="card-head">
        <h2>Conturi și solduri</h2>
        <button className="primary" disabled={busy || !company} onClick={refresh}>Actualizează din maib</button>
      </header>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {GROUPS.map(([id, title, belongs]) => {
        const items = accounts.filter(belongs).sort((a, b) => Number(b.is_default) - Number(a.is_default) || a.name.localeCompare(b.name));
        return items.length ? (
          <section key={id} className="account-group" aria-label={title}>
            <h3>{title} <span className="muted">({items.length})</span></h3>
            <div className="account-cards">{items.map((account) => <AccountCard key={account.id} account={account} bank={bank[account.id]} />)}</div>
          </section>
        ) : null;
      })}
    </section>
  );
}

/* Accesul la maib business. Secretul se scrie aici si nu se mai afiseaza niciodata. */
export function MaibAccess() {
  const [access, setAccess] = useState(null);
  const [clientId, setClientId] = useState("");
  const [secret, setSecret] = useState("");
  const [test, setTest] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    request("/api/bank/maib/settings/")
      .then((data) => { setAccess(data); setClientId(data.client_id); setTest(data.test); })
      .catch((e) => setError(e.message));
  }, []);
  const save = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setAccess(await request("/api/bank/maib/settings/", { method: "POST", body: { client_id: clientId, secret, test } }));
      setSecret("");
      setNotice("Datele au fost salvate.");
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  return (
    <section className="content">
      <h2>Acces maib business</h2>
      <p className="muted">DM doar citește conturile, soldurile și extrasele; nu trimite plăți.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {access && (
        <form onSubmit={save} className="card grid">
          <label>Client ID<input value={clientId} onChange={(e) => setClientId(e.target.value)} autoComplete="off" required /></label>
          <label>Client Secret<input type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="new-password" placeholder={access.has_secret ? "Salvat. Scrie doar dacă îl schimbi." : ""} required={!access.has_secret} /></label>
          <label className="check"><input type="checkbox" checked={test} onChange={(e) => setTest(e.target.checked)} />Mediul de test al băncii</label>
          <button className="primary" disabled={busy}>Salvează</button>
        </form>
      )}
      {access && <p className="muted small">Stare: {access.has_secret ? "acces salvat" : "acces necompletat"}{access.test ? ", mediul de test" : ""}.</p>}
    </section>
  );
}
