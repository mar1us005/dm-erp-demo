/* Scanerele de depozit au deseori un Chrome vechi. Aici se completeaza functiile care lipsesc pe ele;
   pe un browser la zi fisierul nu schimba nimic. Se importa primul in main.jsx. */

function define(target, name, value) {
  if (!target[name]) Object.defineProperty(target, name, { value, writable: true, configurable: true });
}

function at(index) {
  const position = Math.trunc(index) || 0;
  return this[position < 0 ? this.length + position : position];
}

export function install(scope = typeof window === "undefined" ? globalThis : window) {
  if (!scope.globalThis) scope.globalThis = scope;
  define(Array.prototype, "at", at);
  define(String.prototype, "at", at);
  define(String.prototype, "replaceAll", function replaceAll(search, replacement) {
    if (search instanceof RegExp) return this.replace(search, replacement);
    return this.split(String(search)).join(typeof replacement === "function" ? replacement(String(search)) : replacement);
  });
  define(Array.prototype, "flat", function flat(depth = 1) {
    return this.reduce((all, item) => all.concat(Array.isArray(item) && depth > 0 ? item.flat(depth - 1) : [item]), []);
  });
  define(Array.prototype, "flatMap", function flatMap(fn, self) {
    return this.map(fn, self).flat();
  });
  define(Object, "fromEntries", (entries) => {
    const result = {};
    for (const [key, value] of entries) result[key] = value;
    return result;
  });
}

install();
