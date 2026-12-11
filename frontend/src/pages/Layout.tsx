// The frame of every page after login: the top bar with the search, the stale-data warning, the page.
// It loads what every page needs once: how fresh the sources are, and the lookup's window lengths
// (for the labels, dateWindow.ts).
import { useEffect } from "react";
import { Link, Outlet, useLocation } from "react-router";

import type { DateWindow, SourceFreshness } from "../api/types";
import { useApi, type Loaded } from "../api/useApi";
import { AccountMenu } from "../components/AccountMenu";
import { SearchBox } from "../components/SearchBox";
import { FRESHNESS_REFRESH_MS } from "../config";
import { localDay, shortDay } from "../format";
import { T } from "../strings";

export type LayoutContext = { freshness: Loaded<SourceFreshness[]>; dateWindow: Loaded<DateWindow> };

/** The last day a source's data covers: range files (invoices, payments) their last day, the others
 * the day of their export. The day the stale-data warning shows. */
export function dataDay(s: SourceFreshness): string | null {
  return s.known_until ?? (s.newest_data ? localDay(s.newest_data) : null);
}

/** The stale sources grouped by the last day of their data, the oldest day first. */
function staleGroups(stale: SourceFreshness[]): { day: string; sources: string[] }[] {
  const groups = new Map<string, string[]>();
  for (const s of stale) {
    const key = dataDay(s) ?? "";
    groups.set(key, [...(groups.get(key) ?? []), T.source[s.source_id] ?? s.source_id]);
  }
  return [...groups.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)).map(([day, sources]) => ({ day, sources }));
}

export function Layout() {
  const location = useLocation();
  const freshness = useApi<SourceFreshness[]>("/freshness");
  const dateWindow = useApi<DateWindow>("/date-window");
  const { reload } = freshness;

  useEffect(() => {
    const timer = window.setInterval(reload, FRESHNESS_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [reload]);

  useEffect(() => { window.scrollTo(0, 0); }, [location.pathname, location.search]);

  const stale = (freshness.data ?? []).filter((s) => s.is_stale);
  const groups = staleGroups(stale);
  const day = (value: string) => (value ? shortDay(value) : T.dash);

  return (
    <div className="frame">
      <header className="bar">
        <Link to="/" className="bar-name" aria-label={T.bar.home}>{T.appName}</Link>
        <SearchBox />
        <nav className="bar-user" aria-label={T.bar.account}>
          <AccountMenu />
        </nav>
      </header>
      {stale.length > 0 && (
        <div className="stale" role="status">
          <p className="stale-groups">
            <strong>{T.stale.title}</strong>
            {groups.map((g) => (
              <span key={g.day} className="stale-group"><strong>{day(g.day)}</strong> {g.sources.join(", ")}</span>
            ))}
          </p>
          <p className="stale-summary">
            <strong>{T.stale.title}</strong> {T.stale.summary(stale.map((s) => T.source[s.source_id] ?? s.source_id),
                                                              day(groups[0]?.day ?? ""))}
          </p>
          {location.pathname !== "/" && <Link className="stale-more" to="/">{T.stale.details}</Link>}
        </div>
      )}
      <main className="page">
        <Outlet context={{ freshness, dateWindow } satisfies LayoutContext} />
      </main>
    </div>
  );
}
