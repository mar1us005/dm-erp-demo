import { useCallback, useEffect, useState } from "react";
import { request } from "../lib/api.js";

export function useList(url, version = 0) {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const reload = useCallback(() => {
    if (!url) return;
    request(url).then((data) => { setRows(data); setError(""); }).catch((e) => setError(e.message));
  }, [url]);
  useEffect(reload, [reload, version]);
  return { rows, error, setError, reload };
}
