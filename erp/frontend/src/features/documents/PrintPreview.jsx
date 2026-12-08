import React, { useEffect, useRef, useState } from "react";
import { requestHtml } from "../../lib/api.js";
import { remembered } from "../../lib/display.js";
import { useRefs } from "../../state/refs.js";

/* Numele propus la „Salvează ca PDF”: titlul foii (tipul, numarul si clientul), fara caractere interzise in fisiere. */
export const pdfName = (title) => String(title ?? "").replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, " ").trim();

/* Previzualizare: documentul se vede exact cum iese pe hartie. */
export function PrintPreview({ docId, form = "" }) {
  // Limba vine din setari (Setari afisare, altfel cea a firmei); oferta si contul au o singura forma.
  const own = remembered().printlang;
  const firm = useRefs()?.me?.print_lang || "ro";
  const lang = own && own !== "firm" ? own : firm;
  const [html, setHtml] = useState("");
  const [error, setError] = useState("");
  const frame = useRef(null);
  useEffect(() => {
    requestHtml(`/api/documents/${docId}/print/?lang=${lang}${form ? `&form=${form}` : ""}`).then(setHtml).catch((e) => setError(e.message));
  }, [docId, lang, form]);
  // Foaia ia inaltimea ei intreaga: o singura bara de derulare (a mesei), nu una in alta.
  const fit = () => {
    const sheet = frame.current?.contentDocument?.documentElement;
    if (sheet) frame.current.style.height = `${sheet.scrollHeight}px`;
  };
  const print = () => {
    const sheet = frame.current?.contentWindow;
    if (!sheet) return;
    // Browserul propune ca nume al PDF-ului titlul paginii: il luam pe al foii cat dureaza tiparirea.
    const before = document.title;
    const name = pdfName(sheet.document.title);
    if (name) document.title = name;
    const restore = () => { document.title = before; sheet.removeEventListener("afterprint", restore); };
    sheet.addEventListener("afterprint", restore);
    sheet.focus();
    sheet.print();
    setTimeout(restore, 1000);
  };
  return (
    <section className="content full">
      <div className="tools">
        <button className="primary" onClick={print} disabled={!html}>Tipărește sau salvează PDF</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="paper-desk">
        <iframe ref={frame} title="Previzualizare document" className="paper" srcDoc={html} sandbox="allow-same-origin allow-modals" onLoad={fit} />
      </div>
    </section>
  );
}
