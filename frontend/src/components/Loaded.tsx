// What a section shows while its data loads, when loading failed, or when there is nothing.
import type { ReactNode } from "react";

import type { Loaded as LoadedState } from "../api/useApi";
import { T, errorText } from "../strings";

interface Props<T> {
  state: LoadedState<T>;
  notFound?: string;                   // the text for a 404 (e.g. "no such customer")
  children: (data: T) => ReactNode;
}

export function Loaded<T>({ state, notFound, children }: Props<T>) {
  if (state.error) {
    const text = state.error.status === 404 && notFound ? notFound : errorText(state.error.code);
    return (
      <div className="notice notice-error" role="alert">
        <p>{text}</p>
        {state.error.requestId && <p className="quiet">{T.errorId(state.error.requestId)}</p>}
        {state.error.status !== 404 && state.error.status !== 403 && (
          <button type="button" className="button-plain" onClick={state.reload}>{T.retry}</button>
        )}
      </div>
    );
  }
  if (state.data === undefined) {
    return <p className="quiet" aria-live="polite">{T.loading}</p>;
  }
  return <>{children(state.data)}</>;
}
