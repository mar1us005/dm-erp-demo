/* Calculele graficelor de pe pagina de start, fara React, ca sa poata fi testate. */

/** Suma pe scurt pentru axe si etichete: 950, 12,5 mii, 250 mii, 1,2 mil. */
export function shortMoney(value) {
  const number = Number(value) || 0;
  const abs = Math.abs(number);
  const fmt = (n, digits) => n.toLocaleString("ro-MD", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
  if (abs >= 1e6) return `${fmt(number / 1e6, 1)} mil`;
  if (abs >= 1e5) return `${fmt(number / 1e3, 0)} mii`;
  if (abs >= 1e3) return `${fmt(number / 1e3, 1)} mii`;
  return fmt(number, 0);
}

/** Un capat de axa „rotund” deasupra valorii maxime: 1, 2, 2,5 sau 5 ori o putere a lui 10. */
export function niceMax(value) {
  const top = Math.max(Number(value) || 0, 1);
  const power = 10 ** Math.floor(Math.log10(top));
  const step = [1, 2, 2.5, 5, 10].find((m) => m * power >= top);
  return step * power;
}

/** Punctele unei linii intr-un dreptunghi: x dupa pozitie (0..count-1), y dupa valoare (0..max, de jos in sus). */
export function linePoints(values, { width, height, count, max, min = 0 }) {
  const span = max - min || 1;
  const stepX = count > 1 ? width / (count - 1) : 0;
  return values.map((value, index) => [index * stepX, height - ((Number(value) - min) / span) * height]);
}

export const pathOf = (points) => points.map(([x, y], index) => `${index ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

/** Treptele de intensitate pentru harta „când se vinde”: 0 = nimic, 1..4 = din ce in ce mai mult (cuartile). */
export function heatLevels(cells) {
  const values = cells.flat().map(Number).filter((value) => value > 0).sort((a, b) => a - b);
  if (!values.length) return cells.map((row) => row.map(() => 0));
  // Treapta dupa locul valorii in sir: primul sfert = 1, ultimul = 4. Valorile egale primesc aceeasi treapta.
  return cells.map((row) => row.map((raw) => {
    const value = Number(raw);
    if (value <= 0) return 0;
    const rank = values.indexOf(value);
    return Math.min(4, Math.ceil(((rank + 1) / values.length) * 4));
  }));
}

/** Partile unei bare stivuite, in procente din total; partile goale raman, cu latimea 0. */
export function shares(rows) {
  const total = rows.reduce((sum, row) => sum + Math.max(Number(row.value) || 0, 0), 0);
  return rows.map((row) => ({ ...row, share: total ? (Math.max(Number(row.value) || 0, 0) / total) * 100 : 0 }));
}

export const WEEKDAYS = ["Luni", "Marți", "Miercuri", "Joi", "Vineri", "Sâmbătă", "Duminică"];
