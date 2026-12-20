import { useEffect, useState } from "react";
import { apiGet } from "../api";

/**
 * Fetches `path` and (optionally) re-fetches every `intervalMs`.
 * Returns { data, error, loading }.
 */
export function useApi(path, intervalMs = 0) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    if (!path) {
      setLoading(false);
      return () => {
        active = false;
      };
    }
    setLoading(true);

    const load = async () => {
      try {
        const result = await apiGet(path);
        if (active) {
          setData(result);
          setError("");
        }
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setLoading(false);
      }
    };

    load();
    const id = intervalMs ? setInterval(load, intervalMs) : null;

    return () => {
      active = false;
      if (id) clearInterval(id);
    };
  }, [path, intervalMs]);

  return { data, error, loading };
}
