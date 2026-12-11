// The lengths of the lookup's windows (GET /date-window: lookup.date_window), loaded once by Layout,
// as the labels say them, so a label follows the setting the figures were counted with. While they
// load, the labels show T.window.loading.
import { useOutletContext } from "react-router";

import type { LayoutContext } from "./pages/Layout";
import { T } from "./strings";

export interface WindowLabels {
  span: string;        // "12 hónap": a customer's revenue, top items and margin; an item's buyers and margin
  spanIn: string;      // "12 hónapban", after "az utolsó …"
  payment: string;     // the payment score's window
}

export function useWindowLabels(): WindowLabels {
  const { dateWindow } = useOutletContext<LayoutContext>();
  const w = dateWindow.data;
  if (!w) return { span: T.window.loading, spanIn: T.window.loading, payment: T.window.loading };
  return {
    span: T.window.months(w.window_months),
    spanIn: T.window.monthsIn(w.window_months),
    payment: T.window.days(w.payment_window_days),
  };
}
