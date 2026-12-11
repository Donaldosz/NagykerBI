// One invoice and its lines; the margin roles also see each line's cost and margin.
import { useEffect } from "react";
import { Link, useSearchParams } from "react-router";

import type { Invoice, InvoiceLine, LineMargin } from "../api/types";
import { useApi } from "../api/useApi";
import { useAuth } from "../auth";
import { Facts } from "../components/Facts";
import { Loaded } from "../components/Loaded";
import { Numbered, Table, type Column } from "../components/Table";
import { day, money, quantity, share } from "../format";
import { T, errorText } from "../strings";
import { customerPath, itemPath } from "./CustomerPage";

export function InvoicePage() {
  const [params] = useSearchParams();
  const number = params.get("szam") ?? "";
  if (!number) return <p className="notice">{T.invoice.missing}</p>;
  return <InvoiceView key={number} number={number} />;
}

function InvoiceView({ number }: { number: string }) {
  const { user } = useAuth();
  const invoice = useApi<Invoice>("/invoice", { number });
  const margin = useApi<LineMargin[]>(user?.sees_margin ? "/invoice/margin" : null, { number });

  useEffect(() => { document.title = T.pageTitle(T.invoice.title(number)); }, [number]);

  return (
    <Loaded state={invoice} notFound={T.invoice.notFound}>
      {({ invoice: h, customer_name: customerName, lines }) => {
        const byLine = new Map((margin.data ?? []).map((m) => [m.line_no, m]));
        const marginColumns: Column<InvoiceLine>[] = user?.sees_margin ? [
          { header: T.col.cost, numeric: true, cell: (r) => lineCost(byLine.get(r.line_no)) },
          { header: T.col.margin, numeric: true, cell: (r) => (byLine.get(r.line_no)?.in_margin ? money(byLine.get(r.line_no)?.margin_huf) : "") },
          { header: T.col.marginShare, numeric: true, cell: (r) => (byLine.get(r.line_no)?.in_margin ? share(byLine.get(r.line_no)?.margin_share, 1) : "") },
        ] : [];
        return (
          <article className="invoice">
            <header className="customer-head">
              <h1>{T.invoice.title(h.invoice_number)}</h1>
              <p className="customer-ids">
                <span>
                  {T.invoice.customer}{" "}
                  <Link to={customerPath(h.partner_code)}><strong>{customerName ?? h.partner_code}</strong></Link>
                  {customerName && <span className="quiet"> ({h.partner_code})</span>}
                </span>
                {h.is_storno && h.original_invoice_number && (
                  <span className="tag">{T.invoice.storno(h.original_invoice_number)}</span>
                )}
                {h.is_cancelled && h.cancelled_by_invoice_number && (
                  <span className="tag tag-alert">{T.invoice.cancelled(h.cancelled_by_invoice_number)}</span>
                )}
              </p>
            </header>
            <div className="invoice-head">
              <Facts items={[
                [T.invoice.type, h.invoice_type_name],
                [T.invoice.order, h.order_number],
                [T.invoice.issued, day(h.issue_date)],
                [T.invoice.fulfilled, day(h.fulfilment_date)],
                [T.invoice.due, day(h.due_date)],
              ]} />
              <Facts items={[
                [T.invoice.method, h.payment_method_name],
                [T.invoice.status, h.payment_status ? T.paymentStatus[h.payment_status] ?? h.payment_status : null],
                [T.invoice.paidOn, day(h.paid_date)],
                [T.invoice.open, money(h.open_amount, h.currency)],
                [T.invoice.daysLate, h.days_late && h.days_late > 0 ? T.item.days(h.days_late) : null],
              ]} />
              <Facts items={[
                [T.invoice.netTotal, money(h.net, h.currency)],
                [T.invoice.grossTotal, money(h.gross, h.currency)],
                [T.invoice.shipping, h.shipping_method],
              ]} />
            </div>
            <section className="section">
              <h2>{T.invoice.lines}</h2>
              {margin.error && <p className="notice notice-error">{errorText(margin.error.code)}</p>}
              <Table<InvoiceLine>
                rows={lines}
                rowKey={(r) => r.line_no}
                empty={T.invoice.noLines}
                columns={[
                  {
                    header: T.col.item,
                    cell: (r) => (
                      <Numbered n={T.invoice.lineNo(r.line_no)}>
                        {r.item_code ? <Link to={itemPath(r.product_code ?? r.item_code)}>{r.item_code}</Link> : T.dash}
                      </Numbered>
                    ),
                  },
                  { header: T.col.name, wrap: true, cell: (r) => r.item_name },
                  { header: T.col.quantity, numeric: true, cell: (r) => `${quantity(r.quantity)}${r.unit ? ` ${r.unit}` : ""}` },
                  { header: T.col.unitPrice, numeric: true, cell: (r) => money(r.unit_price, r.currency) },
                  { header: T.col.listPrice, numeric: true, cell: (r) => money(r.list_unit_price, r.currency) },
                  { header: T.col.discount, numeric: true, cell: (r) => (r.discount_pct ? quantity(r.discount_pct) : T.dash) },
                  { header: T.col.net, numeric: true, cell: (r) => money(r.net, r.currency) },
                  { header: T.col.deliveryNote, cell: (r) => r.delivery_note_number },
                  ...marginColumns,
                ]}
              />
            </section>
          </article>
        );
      }}
    </Loaded>
  );
}

function lineCost(m: LineMargin | undefined) {
  if (!m) return "";
  if (!m.in_margin) return <span className="quiet">{m.cost_source === "none" ? T.invoice.noCost : T.invoice.notInMargin}</span>;
  return money(m.cost_huf);
}
