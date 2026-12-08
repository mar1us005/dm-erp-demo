import React, { Suspense, useEffect, useState } from "react";
import { Login } from "./features/auth/Login.jsx";
import { getToken, logout, request } from "./lib/api.js";
import { lazyNamed } from "./lib/lazy.js";
import { shellFor } from "./lib/shell.js";

// Scanerul si spatiul de lucru se incarca separat: terminalul depozitarului nu mai aduce tot programul.
const ScanShell = lazyNamed(() => import("./features/counting/ScanShell.jsx"), "ScanShell");
const Workspace = lazyNamed(() => import("./layout/Workspace.jsx"), "Workspace");
const loading = <div className="app-loading" role="status">Se încarcă…</div>;

const onScanner = () => window.location.hash === "#scan";

export default function App() {
  const [logged, setLogged] = useState(Boolean(getToken()));
  const [me, setMe] = useState(null);
  const [scanner, setScanner] = useState(onScanner());
  useEffect(() => {
    const follow = () => setScanner(onScanner());
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  useEffect(() => {
    setMe(null);
    if (logged) request("/api/me/").then(setMe).catch(() => setMe({}));
  }, [logged]);

  if (!logged) return <Login onDone={() => setLogged(true)} />;
  const leave = () => logout().then(() => setLogged(false));
  // Depozitarul lucreaza doar pe scaner. Ceilalti ajung la acelasi ecran cu adresa terminata in #scan.
  const shell = shellFor(me, scanner);
  if (shell === "loading") return loading;
  if (shell === "scan") {
    const keeper = me.role === "storekeeper";
    return <Suspense fallback={loading}><ScanShell me={me} onLogout={leave} onExit={keeper ? undefined : () => { window.location.hash = ""; }} /></Suspense>;
  }
  return <Suspense fallback={loading}><Workspace onLogout={leave} /></Suspense>;
}
