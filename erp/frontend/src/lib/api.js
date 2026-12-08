import { markDown, markUp, unreachableStatus } from "./connection.js";
import { deviceId } from "./device.js";
import { clearWorkDate } from "./workDate.js";

const KEY = "erp-token";

export const OFFLINE = "Fără legătură cu serverul. Ce ai scris rămâne aici; încearcă din nou când revine legătura.";

/** fetch care tine minte starea legaturii: retea cazuta sau server in repornire = banda „Fără legătură”. */
async function send(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    markDown();
    throw new Error(OFFLINE);
  }
  if (unreachableStatus(response.status)) {
    markDown();
    throw new Error(OFFLINE);
  }
  markUp();
  return response;
}

/** Raspunsul serverului ca JSON; o pagina de eroare (HTML) nu mai da „Unexpected token <”. */
function parsed(text, status) {
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return { detail: `Eroare de server (cod ${status}).` };
  }
}

export const getToken = () => sessionStorage.getItem(KEY);
export const clearToken = () => sessionStorage.removeItem(KEY);
export const saveToken = (token) => sessionStorage.setItem(KEY, token);

/* Intoarce { need_code: true } cand contul cere codul din telefon; altfel pastreaza cheia sesiunii. */
export async function login(username, password, code) {
  const body = { username, password, code: code || undefined, device: deviceId() };
  const data = await request("/api/login/", { method: "POST", body, anonymous: true });
  if (data.token) {
    saveToken(data.token);
    clearWorkDate(); // fiecare intrare porneste de la ziua de azi
  }
  return data;
}

export async function logout() {
  try {
    await request("/api/logout/", { method: "POST" });
  } catch {
    /* sesiunea poate fi deja inchisa */
  }
  clearToken();
}

export async function upload(url, form) {
  const response = await send(url, { method: "POST", headers: { Authorization: `Token ${getToken()}` }, body: form });
  const data = parsed(await response.text(), response.status);
  if (!response.ok) throw new Error(errorText(data));
  return data;
}

function errorText(data) {
  if (!data) return "Eroare de server.";
  if (data.detail) return data.detail;
  if (data.non_field_errors) return "Utilizator sau parolă greșită.";
  return Object.entries(data)
    .map(([field, value]) => `${field}: ${[].concat(value).map((v) => (typeof v === "object" ? JSON.stringify(v) : v)).join(" ")}`)
    .join("; ");
}

export async function requestHtml(url) {
  const response = await send(url, { headers: { Authorization: `Token ${getToken()}` } });
  const text = await response.text();
  if (!response.ok) throw new Error(errorText(parsed(text, response.status)));
  return text;
}

export async function downloadFile(url, name) {
  const response = await send(url, { headers: { Authorization: `Token ${getToken()}` } });
  if (!response.ok) throw new Error(errorText(parsed(await response.text(), response.status)));
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

export async function request(url, { method = "GET", body, anonymous = false } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (!anonymous) headers.Authorization = `Token ${getToken()}`;
  const response = await send(url, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const data = parsed(await response.text(), response.status);
  if (response.status === 401 && !anonymous && !url.endsWith("/logout/")) {
    clearToken();
    window.location.reload();
  }
  if (!response.ok) throw new Error(errorText(data));
  return data;
}
