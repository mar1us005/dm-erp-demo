/* Regulile ferestrei de alegere a bancii, fara interfata, ca sa poata fi testate. */

const plain = (text) => String(text ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/* Lista bancilor are coloanele din 1C: BRANCH, MFO cu contul corespondent, denumirea cu adresa, SWIFT cu ACC. */

/** Codul din prima coloana: BRANCH-ul filialei; bancile fara el arata BIC-ul. */
export const branchOf = (bank) => bank.branch || bank.bic || "";

/** Bancile care se potrivesc cu textul scris: toate cuvintele trebuie sa apara in vreo coloana.
    Cele al caror BRANCH incepe cu primul cuvant vin primele. */
export function matchBanks(banks, text) {
  const words = plain(text).split(/\s+/).filter(Boolean);
  if (!words.length) return banks;
  const found = banks.filter((bank) => {
    const haystack = plain(`${bank.branch} ${bank.bic} ${bank.code_1c} ${bank.corr_account} ${bank.name} ${bank.address} ${bank.swift} ${bank.acc}`);
    return words.every((word) => haystack.includes(word));
  });
  const starts = (bank) => plain(branchOf(bank)).startsWith(words[0]);
  return [...found].sort((a, b) => Number(starts(b)) - Number(starts(a)));
}

/** Cele doua litere ale bancii dintr-un IBAN din Moldova (MD24AG… → AG): cu ele porneste cautarea. */
export function ibanBank(account) {
  const clean = String(account ?? "").replace(/\s/g, "").toUpperCase();
  return /^MD\d{2}[A-Z]{2}/.test(clean) ? clean.slice(4, 6) : "";
}

export function bankLabel(bank) {
  if (!bank) return "";
  return branchOf(bank) ? `${bank.name} · ${branchOf(bank)}` : bank.name;
}
