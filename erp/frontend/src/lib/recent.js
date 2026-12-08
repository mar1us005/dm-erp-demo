const LIMIT = 8;
const key = (user) => `erp-recent-${user}`;

/* Ultimele documente deschise de acest utilizator pe acest calculator, cel mai nou primul. */
export function recentDocuments(user, store = localStorage) {
  try {
    const rows = JSON.parse(store.getItem(key(user)) || "[]");
    return Array.isArray(rows) ? rows.filter((row) => row && row.docId && row.docType) : [];
  } catch {
    return [];
  }
}

/** Pune documentul in capul listei; acelasi document nu apare de doua ori. */
export function rememberDocument(user, doc, store = localStorage) {
  if (!user || !doc.docId) return recentDocuments(user, store);
  const rows = [doc, ...recentDocuments(user, store).filter((row) => row.docId !== doc.docId)].slice(0, LIMIT);
  try { store.setItem(key(user), JSON.stringify(rows)); } catch { /* fara memorie locala lista ramane goala */ }
  return rows;
}
