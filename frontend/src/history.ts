// A page's view choices (a tab, a list page, an ordering, an open window) kept in the browser
// history entry of the page, not in its address: the back button brings the page back as it was
// left, and a shared link opens the page as new.
import { useCallback } from "react";
import { useLocation, useNavigate } from "react-router";

type State = Record<string, unknown>;

/**
 * [value, set]: like useState, but stored in this history entry. push: set adds a new entry, so
 * the back button undoes it (an open window closes); otherwise the entry is replaced.
 */
export function useRemembered<T>(key: string, initial: T, push = false): [T, (value: T) => void] {
  const location = useLocation();
  const navigate = useNavigate();
  const state = (location.state ?? {}) as State;
  const value = (key in state ? state[key] : initial) as T;
  const set = useCallback(
    (next: T) => {
      navigate({ pathname: location.pathname, search: location.search, hash: location.hash },
               { replace: !push, state: { ...state, [key]: next } });
    },
    [navigate, location.pathname, location.search, location.hash, state, key, push],
  );
  return [value, set];
}
