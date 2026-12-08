/* Anunturile de pe pagina de start, din datele pe care rolul le vede.
   O zona lipsa (null sau undefined) inseamna ca rolul nu are acces si nu produce anunturi. */

const ORDER = ["danger", "warn", "info", "good"];
const AWAITING = "Trimisă, așteaptă";
const SEND_ERROR = "Eroare la trimitere";

const counted = (count, one, many) => `${count} ${count === 1 ? one : many}`;

export function buildSignals({ drafts, outgoing, incoming, sync, backup }) {
  const signals = [];
  const add = (tone, count, one, many, action) => {
    if (count > 0) signals.push({ tone, count, text: counted(count, one, many), action });
  };

  if (outgoing) {
    add("danger", outgoing.filter((row) => row.refused).length, "factură respinsă de cumpărător", "facturi respinse de cumpărător", "efacturaOutgoing");
    add("danger", outgoing.filter((row) => row.label === SEND_ERROR).length, "factură netrimisă la e-Factura", "facturi netrimise la e-Factura", "efacturaOutgoing");
    add("warn", outgoing.filter((row) => !row.refused && row.label?.startsWith(AWAITING)).length, "factură de semnat în e-Factura", "facturi de semnat în e-Factura", "efacturaOutgoing");
  }
  if (sync?.counts) {
    add("danger", sync.counts.error ?? 0, "eroare la sincronizarea cu 1C", "erori la sincronizarea cu 1C", "sync1c");
  }
  if (incoming) {
    add("info", incoming.filter((row) => !row.receipt && !row.cost_of).length, "factură primită fără intrare în stoc", "facturi primite fără intrare în stoc", "incoming");
  }
  add("info", drafts ?? 0, "document în ciornă", "documente în ciornă", "journal");
  if (sync?.counts) {
    add("info", sync.counts.pending ?? 0, "înregistrare de trimis în 1C", "înregistrări de trimis în 1C", "sync1c");
  }
  if (backup) {
    if (!backup.ok || backup.stale) signals.push({ tone: "danger", text: "Copia de siguranță lipsește sau e veche", action: "backups" });
    else signals.push({ tone: "good", text: "Copia de siguranță e în regulă", action: "backups" });
  }
  if (!signals.length) signals.push({ tone: "good", text: "Nimic de rezolvat" });
  return signals.sort((a, b) => ORDER.indexOf(a.tone) - ORDER.indexOf(b.tone));
}
