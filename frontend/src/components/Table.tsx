// One table for every list on the pages: columns declared once, numbers right-aligned. The first
// column (the invoice number, item code or customer) stays in place when the table is swiped
// sideways (styles.css: .table-wrap), so every row keeps its name in view.
import type { ReactNode } from "react";

export interface Column<R> {
  header: string;
  cell: (row: R) => ReactNode;
  numeric?: boolean;                   // right-aligned, tabular figures
  wrap?: boolean;                      // text that may break into lines (names); the rest stays on one line
}

interface Props<R> {
  caption?: string;                    // for screen readers; the section heading is the visible title
  columns: Column<R>[];
  rows: R[];
  rowKey: (row: R) => string | number;
  empty: string;
  footer?: ReactNode;                  // a <tr> or more under the rows (totals)
}

function cellClass<R>(c: Column<R>): string | undefined {
  return [c.numeric ? "num" : "", c.wrap ? "wrap" : ""].join(" ").trim() || undefined;
}

export function Table<R>({ caption, columns, rows, rowKey, empty, footer }: Props<R>) {
  if (rows.length === 0) return <p className="quiet">{empty}</p>;
  return (
    <div className="table-wrap">
      <table>
        {caption && <caption className="visually-hidden">{caption}</caption>}
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.header} scope="col" className={cellClass(c)}>
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {columns.map((c) => (
                <td key={c.header} className={cellClass(c)}>
                  {c.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        {footer && <tfoot>{footer}</tfoot>}
      </table>
    </div>
  );
}

/** A first cell with a small number before it (a rank, a line number), so the number stays in view too. */
export function Numbered({ n, children }: { n: number | string | null | undefined; children: ReactNode }) {
  return (
    <>
      {n !== null && n !== undefined && <span className="cell-lead">{n}</span>}
      {children}
    </>
  );
}
