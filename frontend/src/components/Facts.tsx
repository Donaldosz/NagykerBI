// A list of labelled values (payment terms, invoice header): label on the left, value on the right.
import type { ReactNode } from "react";

import { T } from "../strings";

export type Fact = [label: string, value: ReactNode, note?: string];

export function Facts({ items }: { items: Fact[] }) {
  return (
    <dl className="facts">
      {items.map(([label, value, note]) => (
        <div key={label} className="fact">
          <dt>{label}</dt>
          <dd>
            {value === null || value === undefined || value === "" ? T.dash : value}
            {note && <span className="quiet fact-note">{note}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}
