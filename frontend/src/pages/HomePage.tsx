// The start page: how current each data source is.
import { useEffect } from "react";
import { useOutletContext } from "react-router";

import type { SourceFreshness } from "../api/types";
import { Loaded } from "../components/Loaded";
import { Table } from "../components/Table";
import { day, moment } from "../format";
import { T } from "../strings";
import type { LayoutContext } from "./Layout";

export function HomePage() {
  const { freshness } = useOutletContext<LayoutContext>();
  useEffect(() => { document.title = T.appName; }, []);

  return (
    <article className="home">
      <h1>{T.home.title}</h1>
      <section className="section">
        <h2>{T.home.freshness}</h2>
        <Loaded state={freshness}>
          {(rows) => (
            <Table<SourceFreshness>
              rows={rows}
              rowKey={(r) => r.source_id}
              empty={T.home.noData}
              columns={[
                { header: T.home.source, cell: (r) => T.source[r.source_id] ?? r.source_id },
                {
                  header: T.home.status,
                  cell: (r) => (r.is_stale === null ? T.dash
                    : <span className={r.is_stale ? "flag flag-alert" : "flag flag-ok"}>{r.is_stale ? T.home.staleWord : T.home.fresh}</span>),
                },
                {   // range files (invoices, payments) cover whole days: their last day, not the midnight after it
                  header: T.home.newest,
                  cell: (r) => (r.known_until ? day(r.known_until) : r.newest_data ? moment(r.newest_data) : T.home.noData),
                },
                { header: T.home.allowed, cell: (r) => (r.max_age_days === null ? T.home.noLimit : T.home.days(r.max_age_days)) },
              ]}
            />
          )}
        </Loaded>
      </section>
    </article>
  );
}
