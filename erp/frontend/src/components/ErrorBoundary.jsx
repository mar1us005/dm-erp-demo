import React from "react";
import { request } from "../lib/api.js";

/* Trimite eroarea in jurnalul serverului; daca nu merge, nu mai incearca nimic. */
export function reportError(error, where = "") {
  const body = { message: String(error?.message ?? error).slice(0, 500), where: String(where).slice(0, 300), stack: String(error?.stack ?? "").slice(0, 3000) };
  request("/api/client-error/", { method: "POST", body }).catch(() => {});
}

/* In loc de ecran alb: ce s-a intamplat si cum continui. Eroarea pleaca si in jurnalul serverului. */
export class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    reportError(error, `${this.props.where ?? ""} ${info?.componentStack?.split("\n").slice(0, 6).join(" ") ?? ""}`);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return (
      <section className="crash" role="alert">
        <h2>{this.props.title ?? "Fereastra nu s-a putut afișa"}</h2>
        <p className="muted">Eroarea a fost trimisă în jurnalul serverului. Datele salvate nu sunt afectate.</p>
        <pre>{String(error.message ?? error)}</pre>
        <div className="crash-actions">
          {this.props.onReset && <button type="button" onClick={() => { this.setState({ error: null }); this.props.onReset(); }}>Închide fereastra</button>}
          <button type="button" className="primary" onClick={() => window.location.reload()}>Reîncarcă aplicația</button>
        </div>
      </section>
    );
  }
}
