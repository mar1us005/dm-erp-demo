import { cleanColumns, setColumns } from "./columns.js";
import { setGrouping } from "./format.js";
import { DEFAULT_KEYS, cleanKeys, setKeys } from "./keys.js";

/* Setarile de afisare: ce se poate alege, aplicarea lor pe <html> si pastrarea locala pentru o pornire fara clipire.
   Pe server se tin pe utilizator (/api/me/display/), ca sa fie aceleasi de pe orice calculator. */

export const OPTIONS = {
  theme: [["light", "Luminoasă"], ["dark", "Întunecată"], ["auto", "Ca Windows"], ["night", "După oră"], ["contrast", "Contrast ridicat"]],
  accent: [["violet", "Violet"], ["blue", "Albastru"], ["green", "Verde"], ["orange", "Portocaliu"], ["graphite", "Grafit"]],
  scale: [["90", "90%"], ["100", "100%"], ["110", "110%"], ["125", "125%"], ["150", "150%"]],
  font: [["inter", "Inter"], ["segoe", "Segoe UI"], ["arial", "Arial"]],
  density: [["compact", "Compactă"], ["normal", "Normală"], ["comfortable", "Aerisită"]],
  toolbar: [["both", "Iconiță și text"], ["icons", "Doar iconițe"], ["text", "Doar text"]],
  buttons: [["small", "Mici"], ["normal", "Normale"], ["large", "Mari"]],
  motion: [["normal", "Normale"], ["reduced", "Reduse"], ["off", "Oprite"]],
  start: [["home", "Pagina de start"], ["products", "Produse"], ["journal", "Jurnal general"], ["restore", "Ferestrele lăsate deschise"]],
  corners: [["round", "Rotunjite"], ["soft", "Ușor rotunjite"], ["square", "Drepte"]],
  zebra: [["off", "Nu"], ["on", "Da"]],
  gridlines: [["off", "Nu"], ["on", "Da"]],
  tablefont: [["small", "Mic"], ["normal", "Normal"], ["large", "Mare"]],
  highlight: [["soft", "Discretă"], ["strong", "Puternică"]],
  statusbar: [["on", "Afișată"], ["off", "Ascunsă"]],
  shortcuts: [["on", "Afișate"], ["off", "Ascunse"]],
  digits: [["normal", "Obișnuite"], ["tabular", "Aliniate în coloană"]],
  weight: [["normal", "Normal"], ["bold", "Mai gros"]],
  numfmt: [["dot", "1.234,50"], ["space", "1 234,50"]],
  stickyhead: [["off", "Nu"], ["on", "Da"]],
  rowhover: [["on", "Da"], ["off", "Nu"]],
  wrapnames: [["off", "Pe un rând"], ["on", "Pe mai multe rânduri"]],
  menuhover: [["off", "La clic"], ["on", "La trecerea mouse-ului"]],
  tabsplace: [["bottom", "Jos"], ["top", "Sus"]],
  focusring: [["normal", "Normal"], ["strong", "Gros"]],
  underline: [["off", "Nu"], ["on", "Da"]],
  scansound: [["on", "Pornit"], ["off", "Oprit"]],
  bellsound: [["off", "Oprit"], ["on", "Pornit"]],
  bellevery: [["1", "La 1 minut"], ["2", "La 2 minute"], ["5", "La 5 minute"]],
  printlang: [["firm", "Cea a firmei"], ["ro", "Română"], ["ru", "Rusă"], ["en", "Engleză"]],
};
export const DEFAULTS = {
  theme: "light", accent: "violet", scale: "100", font: "inter", density: "normal",
  toolbar: "both", buttons: "normal", motion: "normal", start: "home",
  corners: "round", zebra: "off", gridlines: "off", tablefont: "normal", highlight: "soft", statusbar: "on", shortcuts: "on",
  digits: "normal", weight: "normal", numfmt: "dot", stickyhead: "off", rowhover: "on",
  wrapnames: "off", menuhover: "off", tabsplace: "bottom", focusring: "normal", underline: "off",
  scansound: "on", bellsound: "off", bellevery: "1", printlang: "firm",
  keys: DEFAULT_KEYS,
  columns: [],
};
export const ACCENT_SWATCH = { violet: "#6e4aff", blue: "#2563eb", green: "#0f8f6a", orange: "#dd5a12", graphite: "#4b5563" };
const KEY = "dm-display";

/** Doar valorile cunoscute; restul revin la implicit. Combinatiile de taste stau sub „keys”, coloanele proprii sub „columns”. */
export function clean(prefs) {
  const source = prefs && typeof prefs === "object" ? prefs : {};
  const values = Object.fromEntries(Object.entries(DEFAULTS).filter(([key]) => key !== "keys" && key !== "columns").map(([key, fallback]) => {
    const value = String(source[key] ?? fallback);
    return [key, OPTIONS[key].some(([code]) => code === value) ? value : fallback];
  }));
  return { ...values, keys: cleanKeys(source.keys), columns: cleanColumns(source.columns) };
}

/** Tema efectiva: „automata” urmeaza Windows (luminos sau intunecat). */
export function resolveTheme(theme, prefersDark = typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches, hour = new Date().getHours()) {
  if (theme === "auto") return prefersDark ? "dark" : "light";
  // „Dupa ora”: luminoasa ziua, intunecata de la 19 la 7.
  if (theme === "night") return hour >= 19 || hour < 7 ? "dark" : "light";
  return theme;
}

const LOCAL_SCALE = "dm-scale-local";

/** Marimea aleasa doar pentru acest calculator (monitor mare, laptop mic); fara ea ramane cea de pe cont. */
export function localScale(store = typeof localStorage !== "undefined" ? localStorage : null) {
  try {
    const value = store?.getItem(LOCAL_SCALE);
    return OPTIONS.scale.some(([code]) => code === value) ? value : null;
  } catch {
    return null;
  }
}

export function setLocalScale(value, store = localStorage) {
  try {
    if (value) store.setItem(LOCAL_SCALE, value);
    else store.removeItem(LOCAL_SCALE);
  } catch { /* fara memorie locala ramane marimea de pe cont */ }
}

export function apply(prefs, root = typeof document !== "undefined" ? document.documentElement : null) {
  if (!root) return;
  const p = clean(prefs);
  root.dataset.theme = resolveTheme(p.theme);
  root.dataset.accent = p.accent;
  root.dataset.font = p.font;
  root.dataset.density = p.density;
  root.dataset.toolbar = p.toolbar;
  root.dataset.buttons = p.buttons;
  root.dataset.motion = p.motion;
  root.dataset.corners = p.corners;
  root.dataset.zebra = p.zebra;
  root.dataset.gridlines = p.gridlines;
  root.dataset.tablefont = p.tablefont;
  root.dataset.highlight = p.highlight;
  root.dataset.statusbar = p.statusbar;
  root.dataset.shortcuts = p.shortcuts;
  root.dataset.digits = p.digits;
  root.dataset.weight = p.weight;
  root.dataset.stickyhead = p.stickyhead;
  root.dataset.rowhover = p.rowhover;
  root.dataset.wrapnames = p.wrapnames;
  root.dataset.tabsplace = p.tabsplace;
  root.dataset.focusring = p.focusring;
  root.dataset.underline = p.underline;
  setGrouping(p.numfmt);
  setKeys(p.keys);
  setColumns(p.columns);
  // Marimea se aplica pe aplicatie (#root), cu inaltimea compensata, ca ferestrele sa ramana cat ecranul.
  root.style.setProperty("--zoom", String(Number(localScale() ?? p.scale) / 100));
}

export function remember(prefs) {
  try { localStorage.setItem(KEY, JSON.stringify(clean(prefs))); } catch { /* doar pentru acest calculator */ }
}

export function remembered() {
  try { return clean(JSON.parse(localStorage.getItem(KEY) || "null")); } catch { return { ...DEFAULTS }; }
}

/** La pornire: setarile tinute minte pe acest calculator, pana sosesc cele de pe server. Tema automata se
    reaplica singura cand Windows trece din luminos in intunecat. */
export function boot() {
  apply(remembered());
  const media = typeof window !== "undefined" ? window.matchMedia?.("(prefers-color-scheme: dark)") : null;
  media?.addEventListener?.("change", () => apply(remembered()));
  // Tema „dupa ora” se schimba singura la 7 si la 19.
  if (typeof window !== "undefined") setInterval(() => { if (remembered().theme === "night") apply(remembered()); }, 600000);
}

/* Ferestrele lasate deschise, pentru pornirea „ca data trecuta”. Documentele noi nesalvate si tiparirile nu se pastreaza. */
export function keepWindows(user, windows) {
  const kept = windows.filter((w) => !w.key.startsWith("new-") && w.view?.kind !== "print").map(({ key, title, view }) => ({ key, title, view }));
  try { localStorage.setItem(`dm-windows-${user}`, JSON.stringify(kept.slice(-12))); } catch { /* fara memorie locala */ }
}

export function keptWindows(user) {
  try { return JSON.parse(localStorage.getItem(`dm-windows-${user}`) || "[]"); } catch { return []; }
}

/** Marirea aplicatiei (1 la 100%). Pozitiile mouse-ului sunt in pixeli de ecran; elementele plasate de noi
    (meniul de clic dreapta) sunt in pixelii aplicatiei marite, deci se impart la ea. */
export function appZoom() {
  if (typeof document === "undefined") return 1;
  const root = document.getElementById("root");
  const zoom = root ? Number(getComputedStyle(root).zoom) : 1;
  return Number.isFinite(zoom) && zoom > 0 ? zoom : 1;
}

/* Aspecte gata facute: cateva alegeri puse impreuna. Restul setarilor raman cum sunt. */
export const PRESETS = [
  ["Clasic", { density: "normal", tablefont: "normal", buttons: "normal", toolbar: "both", zebra: "off", scale: "100", focusring: "normal", weight: "normal" }],
  ["Compact", { density: "compact", tablefont: "small", buttons: "small", toolbar: "icons", zebra: "on", scale: "100", stickyhead: "on" }],
  ["Mare", { density: "comfortable", tablefont: "large", buttons: "large", toolbar: "both", scale: "125", focusring: "strong", weight: "bold" }],
];

/** Aspectul gata facut care se potriveste cu setarile de acum, daca e unul. */
export const presetOf = (prefs) => PRESETS.find(([, values]) => Object.entries(values).every(([key, value]) => prefs[key] === value))?.[0] ?? "";
