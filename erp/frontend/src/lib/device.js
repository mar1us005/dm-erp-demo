/* Nume scurt pentru dispozitiv din antetul browserului: "Chrome pe Windows". */
const BROWSERS = [[/Edg\//, "Edge"], [/OPR\/|Opera/, "Opera"], [/Firefox\//, "Firefox"], [/Chrome\//, "Chrome"], [/Safari\//, "Safari"]];
const SYSTEMS = [[/Windows/, "Windows"], [/Android/, "Android"], [/iPhone|iPad/, "iPhone sau iPad"], [/Mac OS X|Macintosh/, "Mac"], [/Linux/, "Linux"]];

const first = (list, text) => list.find(([pattern]) => pattern.test(text))?.[1];

export function deviceName(userAgent) {
  const text = userAgent || "";
  const browser = first(BROWSERS, text);
  const system = first(SYSTEMS, text);
  if (!browser && !system) return text ? text.slice(0, 40) : "Dispozitiv necunoscut";
  return [browser ?? "Browser", system].filter(Boolean).join(" pe ");
}

export const when = (value) => (value ? new Date(value).toLocaleString("ro-MD", { dateStyle: "short", timeStyle: "short" }) : "—");

export const bytes = (value) => {
  const size = Number(value || 0);
  const [unit, amount] = size >= 1024 ** 3 ? ["GB", size / 1024 ** 3] : ["MB", size / 1024 ** 2];
  return `${amount.toLocaleString("ro-MD", { maximumFractionDigits: 1 })} ${unit}`;
};

const DEVICE_KEY = "erp-device";

/* Codul aparatului: ramane in browser, ca administratorul sa-i poata da un nume („Casa 1”) care se vede in jurnale. */
export function deviceId() {
  try {
    let id = localStorage.getItem(DEVICE_KEY);
    if (!id) {
      id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
      localStorage.setItem(DEVICE_KEY, id);
    }
    return id;
  } catch {
    return undefined; // browser fara memorie locala: aparatul ramane fara nume
  }
}
