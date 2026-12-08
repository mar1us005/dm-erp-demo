import "./lib/oldBrowsers.js";
import React from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/300.css";
import App from "./App.jsx";
import { ConnectionBanner } from "./components/ConnectionBanner.jsx";
import { ErrorBoundary, reportError } from "./components/ErrorBoundary.jsx";
import "./styles/index.css";
import { OFFLINE } from "./lib/api.js";
import { boot } from "./lib/display.js";

/* Tema si marimea tinute minte pe acest calculator se aplica inainte de prima afisare (fara clipire). */
boot();

/* Erorile din afara ferestrelor (clicuri, cereri) ajung si ele in jurnalul serverului. */
window.addEventListener("error", (event) => reportError(event.error ?? event.message, "window"));
// Fara legatura cu serverul eroarea n-ar avea pe unde pleca, iar banda „Fără legătură” spune deja ce e.
window.addEventListener("unhandledrejection", (event) => { if (event.reason?.message !== OFFLINE) reportError(event.reason, "promise"); });

createRoot(document.getElementById("root")).render(<><ConnectionBanner /><ErrorBoundary where="aplicatie"><App /></ErrorBoundary></>);
