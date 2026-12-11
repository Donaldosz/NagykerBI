// Stock in a table cell: the quantity of the previous day's closing, or "no stock data" — never a
// made-up 0 for an item whose stock is not tracked.
import type { Stock } from "../api/types";
import { moment, quantity } from "../format";
import { T } from "../strings";

export function StockText({ stock, unit }: { stock: Pick<Stock, "stock_qty" | "stock_known_at">; unit?: string | null }) {
  if (stock.stock_qty === null || stock.stock_qty === undefined) {
    return <span className="quiet">{T.item.noStock}</span>;
  }
  return (
    <span title={stock.stock_known_at ? T.item.asOf(moment(stock.stock_known_at)) : undefined}>
      {quantity(stock.stock_qty)}{unit ? ` ${unit}` : ""}
    </span>
  );
}
