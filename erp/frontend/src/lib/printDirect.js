/* Tiparul direct: foaia se pregateste intr-un cadru ascuns si se deschide imediat fereastra de tipar a browserului,
   fara fila intermediara cu buton. Numele propus la „Salveaza ca PDF” e titlul foii (tipul, numarul, clientul). */
import { requestHtml } from "./api.js";
import { remembered } from "./display.js";

/** Numele unui fisier fara caracterele interzise de Windows. */
export const pdfName = (title) => String(title ?? "").replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, " ").trim();

/** Limba tiparului: cea aleasa in Setari afisare, altfel cea a firmei. */
export function printLanguage(me) {
  const own = remembered().printlang;
  return own && own !== "firm" ? own : me?.print_lang || "ro";
}

/** Adresa foii unui document (form: "warranty" pentru certificatul de garantie). */
export const printUrl = (docId, lang, form = "") => `/api/documents/${docId}/print/?lang=${lang}${form ? `&form=${form}` : ""}`;

/** Tipareste o foaie HTML gata facuta. Intoarce o promisiune care se implineste cand fereastra de tipar s-a inchis. */
export function printHtml(html) {
  return new Promise((resolve) => {
    const frame = document.createElement("iframe");
    frame.setAttribute("aria-hidden", "true");
    frame.setAttribute("sandbox", "allow-same-origin allow-modals");
    frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
    const before = document.title;
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      document.title = before;
      // Firefox inchide tiparul abia dupa ce a citit cadrul: il scoatem putin mai tarziu.
      setTimeout(() => frame.remove(), 1000);
      resolve();
    };
    frame.onload = () => {
      const sheet = frame.contentWindow;
      if (!sheet) { finish(); return; }
      const name = pdfName(sheet.document.title);
      if (name) document.title = name;
      sheet.addEventListener("afterprint", finish);
      sheet.focus();
      sheet.print();
      // Chrome si Edge asteapta inchiderea ferestrei in print(); pentru ceilalti ramane „afterprint” sau un minut.
      setTimeout(finish, 60000);
    };
    frame.srcdoc = html;
    document.body.append(frame);
  });
}

/** Tipareste documentul: aduce foaia de pe server si deschide direct fereastra de tipar. */
export async function printDocument(docId, me, form = "") {
  const html = await requestHtml(printUrl(docId, printLanguage(me), form));
  await printHtml(html);
}

/** Mai multe documente deodata (bifate in jurnal): o singura fereastra de tipar, fiecare document de la pagina noua. */
export async function printDocuments(ids, me) {
  if (ids.length === 1) return printDocument(ids[0], me);
  const html = await requestHtml(`/api/documents/print-many/?ids=${ids.join(",")}&lang=${printLanguage(me)}`);
  return printHtml(html);
}
