/* Regulile ecranului de prețuri, fără interfață: comparația cu piața, filtrele rapide și schimbarea în grup. */

/** Cu cât la sută e prețul nostru peste (pozitiv) sau sub (negativ) cel mai mic preț al concurenților. */
export function marketGap(price, market) {
  if (!Number(price) || !Number(market)) return null;
  return Math.round(((Number(price) - Number(market)) / Number(market)) * 100);
}

/** Prețul rotunjit în sus la primul număr întreg terminat în 9 (2893 → 2899). Prețurile mici rămân cum sunt. */
export function roundNine(value) {
  if (!(value >= 20)) return value;
  const whole = Math.ceil(value);
  return whole % 10 === 9 ? whole : Math.ceil((whole + 1) / 10) * 10 - 1;
}

/**
 * Prețul nou după regula aleasă: cost + X%, cel mai mic concurent − Y lei, sau prețul de acum ± X%.
 * null când regula nu are din ce socoti (fără cost, fără preț de piață).
 */
export function newPrice(rule, product, market) {
  let value = null;
  if (rule.kind === "cost" && Number(product.avg_cost)) value = Number(product.avg_cost) * (1 + Number(rule.value || 0) / 100);
  if (rule.kind === "market" && Number(market)) value = Number(market) - Number(rule.value || 0);
  if (rule.kind === "percent" && Number(product.sale_price)) value = Number(product.sale_price) * (1 + Number(rule.value || 0) / 100);
  if (value == null || !(value > 0)) return null;
  value = Math.round(value * 100) / 100;
  return rule.nine ? roundNine(value) : value;
}

export const QUICK = [
  ["", "Toate"], ["none", "Fără preț"], ["below", "Sub cost"], ["market", "Cu preț la concurenți"],
  ["dearer", "Mai scump decât piața"], ["cheaper", "Mai ieftin decât piața cu peste 5%"],
];

/** Produsul trece de filtrul rapid? market = cel mai mic preț al concurenților, în lei; price = prețul nostru în lei. */
export function passes(kind, product, market, price = product.sale_price) {
  const gap = marketGap(price, market);
  if (kind === "none") return !Number(product.sale_price);
  if (kind === "below") return product.avg_cost != null && Number(price) > 0 && Number(price) < Number(product.avg_cost);
  if (kind === "market") return Boolean(Number(market));
  if (kind === "dearer") return gap != null && gap > 0;
  if (kind === "cheaper") return gap != null && gap < -5;
  return true;
}

/** Grupa produsului este chiar grupa aleasă sau o subgrupă a ei. */
export function inGroup(groups, id, chosen) {
  const parents = new Map(groups.map((group) => [group.id, group.parent ?? null]));
  for (let node = id, guard = 0; node != null && guard < 30; node = parents.get(node), guard += 1) if (node === Number(chosen)) return true;
  return false;
}

/** Grupele în ordinea arborelui, fiecare cu adâncimea și drumul ei întreg („Monitoare / BenQ”). */
export function groupOptions(groups) {
  const children = new Map();
  for (const group of groups) {
    const key = group.parent ?? null;
    if (!children.has(key)) children.set(key, []);
    children.get(key).push(group);
  }
  const out = [];
  const walk = (parent, depth, trail) => {
    const level = [...(children.get(parent) ?? [])].sort((a, b) => a.name.localeCompare(b.name, "ro"));
    for (const group of level) {
      if (depth > 12) return;
      const path = trail ? `${trail} / ${group.name}` : group.name;
      out.push({ id: group.id, name: group.name, depth, path });
      walk(group.id, depth + 1, path);
    }
  };
  walk(null, 0, "");
  return out;
}

/** Grupa aleasă și toate subgrupele ei, ca mulțime; null când nu e aleasă niciuna. Se socotește o dată, nu la fiecare produs. */
export function groupIds(groups, chosen) {
  if (!chosen) return null;
  const ids = new Set([Number(chosen)]);
  for (let grew = true, guard = 0; grew && guard < 30; guard += 1) {
    grew = false;
    for (const group of groups) {
      if (group.parent != null && ids.has(group.parent) && !ids.has(group.id)) { ids.add(group.id); grew = true; }
    }
  }
  return ids;
}
