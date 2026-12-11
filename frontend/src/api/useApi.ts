// Loading one API answer for a page section: data, error and loading state, cancelled when the
// section goes away or asks for something else, and reloadable.
import { useCallback, useEffect, useState } from "react";

import { ApiError, apiGet, type Params } from "./client";

export interface Loaded<T> {
  data: T | undefined;
  error: ApiError | undefined;
  loading: boolean;
  reload: () => void;
}

/** GET path with params; nothing is fetched while path is null. */
export function useApi<T>(path: string | null, params?: Params): Loaded<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<ApiError>();
  const [loading, setLoading] = useState(path !== null);
  const [round, setRound] = useState(0);
  const key = JSON.stringify(params ?? {});

  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    setLoading(true);
    setError(undefined);
    apiGet<T>(path, JSON.parse(key) as Params, controller.signal)
      .then((answer) => { setData(answer); setLoading(false); })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        setError(cause instanceof ApiError ? cause : new ApiError(0, "error"));
        setData(undefined);
        setLoading(false);
      });
    return () => controller.abort();
  }, [path, key, round]);

  const reload = useCallback(() => setRound((n) => n + 1), []);
  return { data, error, loading, reload };
}
