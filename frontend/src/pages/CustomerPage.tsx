// The customer page: the status strip on top (what a phone call needs first), then sections that
// each load on their own, so a slow or failing one does not hold up the rest. Where the two columns
// do not fit side by side (styles.css: .customer-tabs), a switch under the strip shows one group of
// sections at a time; the chosen group, the invoice page and the ordering stay in the browser
// history (useRemembered), so the back button returns to them.
import { useEffect } from "react";
import { Link, useNavigate, useParams } from "react-router";

import type { Loaded as LoadedState } from "../api/useApi";
import type {
  Customer, CustomerMargin, InvoicePage, InvoiceSummary, LapsedItem, OpenItem, OpenItems, RevenueMonth, TopItem,
} from "../api/types";
import { useApi } from "../api/useApi";
import { useAuth } from "../auth";
import { Dialog } from "../components/Dialog";
import { Facts } from "../components/Facts";
import { Loaded } from "../components/Loaded";
import { MonthChart, type Detail } from "../components/MonthChart";
import { StockText } from "../components/StockText";
import { Switch } from "../components/Switch";
import { Numbered, Table } from "../components/Table";
import { INVOICE_PAGE_SIZE, PARTNER_CODE } from "../config";
import { useWindowLabels } from "../dateWindow";
import { addDecimals, change, compact, day, money, monthName, quantity, share } from "../format";
import { useRemembered } from "../history";
import { T } from "../strings";
import { NotFoundPage } from "./NotFoundPage";

const AGING_ORDER = ["not_due", "1_30", "31_60", "61_90", "over_90"];
const NOT_ON_CREDIT = "not_on_credit";  // the aging bar's last part: CSS class aging-not_on_credit
const CHART_MONTHS = 12;               // a chart's months (dbt macro chart_months): the API sends twice as many

type Tab = "invoices" | "items" | "details";

export function customerPath(code: string): string {
  return `/vevo/${encodeURIComponent(code)}`;
}

export function invoicePath(number: string): string {
  return `/szamla?${new URLSearchParams({ szam: number })}`;
}

export function itemPath(code: string): string {
  return `/cikk?${new URLSearchParams({ kod: code })}`;
}

/** The route: a new customer starts a fresh page (paging and switches reset). */
export function CustomerRoute() {
  const { code = "" } = useParams();
  if (!PARTNER_CODE.test(code)) return <NotFoundPage />;
  return <CustomerPage key={code} code={code} />;
}

function CustomerPage({ code }: { code: string }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const base = `/customers/${encodeURIComponent(code)}`;
  const customer = useApi<Customer>(base);
  const openItems = useApi<OpenItems>(`${base}/open-items`);
  const margin = useApi<CustomerMargin>(user?.sees_margin ? `${base}/margin` : null);
  const [tab, setTab] = useRemembered<Tab>("tab", "invoices");
  const [monthsOpen, setMonthsOpen] = useRemembered("months", false, true);

  useEffect(() => {
    if (customer.data) document.title = T.pageTitle(customer.data.customer_name ?? code);
  }, [customer.data, code]);

  return (
    <Loaded state={customer} notFound={T.customer.notFound}>
      {(c) => (
        <article className="customer">
          <header className="customer-head">
            <h1>{c.customer_name ?? c.partner_code}</h1>
            <p className="customer-ids">
              <span>{T.customer.code} <strong>{c.partner_code}</strong></span>
              {c.vat_number && <span>{T.customer.vat} <strong>{c.vat_number}</strong></span>}
              {c.is_placeholder && <span className="tag">{T.customer.placeholder}</span>}
              {c.in_latest_full_export === false && <span className="tag">{T.customer.notInExport}</span>}
            </p>
          </header>
          <StatusStrip customer={c} openItems={openItems.data} onMonths={() => setMonthsOpen(true)} />
          <div className="customer-tabs">
            <Switch<Tab> wide label={T.customer.sections} value={tab} onChange={setTab} choices={[
              { value: "invoices", label: T.customer.tabInvoices },
              { value: "items", label: T.customer.tabItems },
              { value: "details", label: T.customer.tabDetails },
            ]} />
          </div>
          <div className="customer-body" data-tab={tab}>
            <div className="customer-main">
              <section className="section" data-tab="invoices">
                <h2>{T.customer.openItems}</h2>
                <Loaded state={openItems}>{(o) => <OpenItemsTable items={o.items} />}</Loaded>
              </section>
              <InvoicesSection base={base} />
              <TopItemsSection base={base} />
              <LapsedItemsSection base={base} />
            </div>
            <aside className="customer-side">
              {user?.sees_margin && <MarginSection margin={margin} />}
              <section className="section" data-tab="details">
                <h2>{T.customer.payment}</h2>
                <Facts items={[
                  [T.customer.method, c.payment_method_name],
                  [T.customer.term, c.payment_term_days === null ? null : T.customer.termDays(c.payment_term_days), T.customer.termNote],
                  [T.customer.paysLater, c.pays_later === null ? null : c.pays_later ? T.yes : T.no],
                  [T.customer.creditLimit, c.credit_limit === null ? T.customer.noLimit : money(c.credit_limit, c.currency)],
                  [T.customer.currency, c.currency],
                  [T.customer.priceColumn, c.price_column_name],
                  [T.customer.group, c.group_name],
                ]} />
              </section>
              <section className="section" data-tab="details">
                <h2>{T.customer.reach}</h2>
                <Facts items={[
                  [T.customer.address, [c.zipcode, c.city, c.street].filter(Boolean).join(" ") || null],
                  [T.customer.email, c.email ? <a href={`mailto:${c.email}`}>{c.email}</a> : null],
                ]} />
                <h3>{T.customer.contacts}</h3>
                {c.contacts.length === 0 ? <p className="quiet">{T.customer.noContacts}</p> : (
                  <ul className="contacts">
                    {c.contacts.map((p, i) => (
                      <li key={`${p.contact_name}-${i}`}>
                        <span className="contact-name">{p.contact_name ?? T.dash}</span>
                        {p.position && <span className="quiet"> {p.position}</span>}
                        {p.is_default && <span className="tag">{T.customer.defaultContact}</span>}
                        {p.is_finance_contact && <span className="tag">{T.customer.financeContact}</span>}
                        <span className="contact-ways">
                          {p.phone && <span>{T.customer.phone}: <a href={`tel:${p.phone}`}>{p.phone}</a></span>}
                          {p.mobile && <span>{T.customer.mobile}: <a href={`tel:${p.mobile}`}>{p.mobile}</a></span>}
                          {p.email && <a href={`mailto:${p.email}`}>{p.email}</a>}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
              {c.description && (
                <section className="section" data-tab="details">
                  <h2>{T.customer.note}</h2>
                  <p className="note">{c.description}</p>
                </section>
              )}
            </aside>
          </div>
          <Dialog open={monthsOpen} title={T.customer.monthsTitle} wide onClose={() => navigate(-1)}>
            <MonthsChart base={base} margin={margin.data} />
          </Dialog>
        </article>
      )}
    </Loaded>
  );
}

function StatusStrip({ customer: c, openItems, onMonths }: {
  customer: Customer; openItems: OpenItems | undefined; onMonths: () => void;
}) {
  const balances = c.balances.filter((b) => b.open_invoice_count > 0);
  const overdue = balances.filter((b) => b.overdue_invoice_count > 0);
  const score = c.payment_score;
  const rating = score.payment_rating ?? "too_few";
  const labels = useWindowLabels();
  return (
    <section className="strip" aria-label={T.customer.rating}>
      <div className="strip-cell">
        <h2 className="strip-label">{T.customer.open}</h2>
        {balances.length === 0 ? <p className="strip-value quiet">{T.customer.nothingOpen}</p> : balances.map((b) => (
          <p key={b.currency} className="strip-value">
            {money(b.open_amount, b.currency)}
            <span className="strip-note">{T.customer.invoices(b.open_invoice_count)}</span>
          </p>
        ))}
      </div>
      <div className={overdue.length ? "strip-cell strip-alert" : "strip-cell"}>
        <h2 className="strip-label">{T.customer.overdue}</h2>
        {overdue.length === 0 ? <p className="strip-value quiet">{money("0", c.currency)}</p> : overdue.map((b) => (
          <p key={b.currency} className="strip-value">
            {money(b.overdue_amount, b.currency)}
            <span className="strip-note">
              {T.customer.invoices(b.overdue_invoice_count)}
              {b.max_days_overdue !== null && `, ${T.customer.maxOverdue(b.max_days_overdue)}`}
            </span>
          </p>
        ))}
      </div>
      <div className={`strip-cell strip-rating rating-${rating}`}>
        <h2 className="strip-label">{T.customer.rating}</h2>
        <p className="strip-value">{T.rating[rating] ?? rating}</p>
        <p className="strip-note">
          {score.on_time_share !== null && T.customer.onTime(share(score.on_time_share))}
          {score.avg_days_late !== null && `, ${T.customer.avgLate(quantity(score.avg_days_late))}`}
        </p>
        {score.judged_invoice_count !== null && (
          <p className="strip-note">{T.customer.judged(labels.payment, score.judged_invoice_count)}</p>
        )}
      </div>
      <div className="strip-cell">
        <h2 className="strip-label">{T.customer.revenue(labels.span)}</h2>
        <p className="strip-value">{money(c.revenue_recent_huf)}</p>
        <p className="strip-note">{T.customer.previous(labels.span, money(c.revenue_previous_huf))}</p>
        <button type="button" className="link-button strip-more" onClick={onMonths}>{T.customer.byMonth}</button>
      </div>
      {openItems && <AgingBar data={openItems} />}
    </section>
  );
}

/** Every open amount (in HUF), so the bar adds up to "Nyitott": the invoices on credit by age band,
 *  a scale read left (not yet due) to right (over 90 days), then, set apart at the right end, those
 *  not on credit (cash on delivery, card, prepaid): money the courier or the terminal still has to
 *  settle, not the customer's lateness. */
function AgingBar({ data }: { data: OpenItems }) {
  const part = (key: string, label: string, items: OpenItem[]) => {
    const total = addDecimals(items.map((i) => i.open_amount_huf));
    return { key, label, total, value: Math.max(0, Number(total)) };
  };
  const onCredit = data.items.filter((i) => i.counts_for_lateness);
  const parts = [
    ...AGING_ORDER.map((band) => part(band, T.aging[band] ?? band, onCredit.filter((i) => i.aging_bucket === band))),
    part(NOT_ON_CREDIT, T.customer.notOnCreditPart, data.items.filter((i) => !i.counts_for_lateness)),
  ].filter((p) => p.value > 0);
  const sum = parts.reduce((s, p) => s + p.value, 0);
  if (sum === 0) return null;
  return (
    <figure className="aging">
      <figcaption className="strip-label">
        {T.customer.aging}
        {data.payments_known_until && <span className="quiet"> ({T.customer.agingNote(day(data.payments_known_until))})</span>}
      </figcaption>
      <div className="aging-bar" aria-hidden="true">
        {parts.map((p) => (
          <span key={p.key} className={`aging-part aging-${p.key}`} style={{ width: `${(p.value / sum) * 100}%` }} />
        ))}
      </div>
      <ul className="aging-legend">
        {parts.map((p) => (
          <li key={p.key}>
            <span className={`aging-key aging-${p.key}`} aria-hidden="true" />
            {p.label} <strong>{money(p.total)}</strong>
          </li>
        ))}
      </ul>
    </figure>
  );
}

/** Days past due and age of an open invoice: red and banded only if the customer had a due date to
 *  meet (on credit); not on credit, the days stay grey and the age says how it is paid. */
function PastDue({ item: r }: { item: OpenItem }) {
  if (r.days_past_due <= 0) return <>{T.dash}</>;
  return <span className={r.counts_for_lateness ? "late" : "quiet"}>{r.days_past_due}</span>;
}

function Age({ item: r }: { item: OpenItem }) {
  if (!r.counts_for_lateness) {
    return <span className="quiet">{T.customer.notOnCredit(r.payment_method_name)}</span>;
  }
  if (!r.aging_bucket) return <>{T.dash}</>;
  return <span className={`aging-word aging-text-${r.aging_bucket}`}>{T.aging[r.aging_bucket] ?? r.aging_bucket}</span>;
}

function OpenItemsTable({ items }: { items: OpenItem[] }) {
  return (
    <Table<OpenItem>
      rows={items}
      rowKey={(r) => r.invoice_number}
      empty={T.customer.noOpenItems}
      columns={[
        { header: T.col.invoice, cell: (r) => <Link to={invoicePath(r.invoice_number)}>{r.invoice_number}</Link> },
        { header: T.col.issued, cell: (r) => day(r.issue_date) },
        { header: T.col.due, cell: (r) => day(r.due_date) },
        { header: T.col.pastDue, numeric: true, cell: (r) => <PastDue item={r} /> },
        { header: T.col.aging, cell: (r) => <Age item={r} /> },
        { header: T.col.gross, numeric: true, cell: (r) => money(r.gross, r.currency) },
        { header: T.col.open, numeric: true, cell: (r) => money(r.open_amount, r.currency) },
        { header: T.col.status, cell: (r) => T.paymentStatus[r.payment_status] ?? r.payment_status },
      ]}
    />
  );
}

function InvoicesSection({ base }: { base: string }) {
  const [page, setPage] = useRemembered("invoicePage", 1);
  const invoices = useApi<InvoicePage>(`${base}/invoices`, { page, size: INVOICE_PAGE_SIZE });
  return (
    <section className="section" data-tab="invoices">
      <h2>{T.customer.invoiceList}</h2>
      <Loaded state={invoices}>
        {(p) => {
          const from = p.total === 0 ? 0 : (p.page - 1) * p.size + 1;
          const to = Math.min(p.page * p.size, p.total);
          return (
            <>
              <Table<InvoiceSummary>
                rows={p.items}
                rowKey={(r) => r.invoice_number}
                empty={T.customer.noInvoices}
                columns={[
                  { header: T.col.invoice, cell: (r) => <Link to={invoicePath(r.invoice_number)}>{r.invoice_number}</Link> },
                  { header: T.col.issued, cell: (r) => day(r.issue_date) },
                  { header: T.col.due, cell: (r) => day(r.due_date) },
                  { header: T.col.net, numeric: true, cell: (r) => money(r.net, r.currency) },
                  { header: T.col.gross, numeric: true, cell: (r) => money(r.gross, r.currency) },
                  { header: T.col.status, cell: (r) => (r.payment_status ? T.paymentStatus[r.payment_status] ?? r.payment_status : T.dash) },
                  { header: T.col.paid, cell: (r) => day(r.paid_date) },
                  { header: T.col.late, numeric: true, cell: (r) => (r.days_late && r.days_late > 0 ? <span className="late">{r.days_late}</span> : T.dash) },
                ]}
              />
              {p.total > p.size && (
                <nav className="pager" aria-label={T.customer.invoiceList}>
                  <button type="button" className="button-plain" disabled={p.page <= 1} onClick={() => setPage(p.page - 1)}>{T.customer.prev}</button>
                  <span>{T.customer.pageOf(from, to, p.total)}</span>
                  <button type="button" className="button-plain" disabled={to >= p.total} onClick={() => setPage(p.page + 1)}>{T.customer.next}</button>
                </nav>
              )}
            </>
          );
        }}
      </Loaded>
    </section>
  );
}

function TopItemsSection({ base }: { base: string }) {
  const [by, setBy] = useRemembered<"invoices" | "revenue">("topItemsBy", "invoices");
  const items = useApi<TopItem[]>(`${base}/top-items`, { by });
  const labels = useWindowLabels();
  return (
    <section className="section" data-tab="items">
      <div className="section-head">
        <h2>{T.customer.topItems(labels.span)}</h2>
        <Switch label={T.customer.topItems(labels.span)} value={by} onChange={setBy} choices={[
          { value: "invoices", label: T.customer.byInvoices },
          { value: "revenue", label: T.customer.byRevenue },
        ]} />
      </div>
      <Loaded state={items}>
        {(rows) => (
          <Table<TopItem>
            rows={rows}
            rowKey={(r) => r.item_code}
            empty={T.customer.noTopItems(labels.spanIn)}
            columns={[
              {
                header: T.col.item,
                cell: (r) => (
                  <Numbered n={by === "invoices" ? r.rank_by_invoices : r.rank_by_revenue}>
                    <Link to={itemPath(r.item_code)}>{r.item_code}</Link>
                  </Numbered>
                ),
              },
              { header: T.col.name, wrap: true, cell: (r) => r.item_name },
              { header: T.col.count, numeric: true, cell: (r) => r.invoice_count },
              { header: T.col.quantity, numeric: true, cell: (r) => `${quantity(r.quantity)}${r.unit ? ` ${r.unit}` : ""}` },
              { header: T.col.revenue, numeric: true, cell: (r) => money(r.revenue_huf) },
              { header: T.col.lastBought, cell: (r) => day(r.last_bought_date) },
              { header: T.col.lastPrice, numeric: true, cell: (r) => money(r.last_net_unit_price, r.last_currency) },
              { header: T.col.stock, numeric: true, cell: (r) => <StockText stock={r.stock} unit={r.unit} /> },
            ]}
          />
        )}
      </Loaded>
    </section>
  );
}

function LapsedItemsSection({ base }: { base: string }) {
  const lapsed = useApi<LapsedItem[]>(`${base}/lapsed-items`);
  if (!lapsed.error && !lapsed.data?.length) return null;         // nothing lapsed: no section at all
  return (
    <section className="section" data-tab="items">
      <h2>{T.customer.lapsed}</h2>
      <Loaded state={lapsed}>
        {(rows) => (
          <ul className="lapsed">
            {rows.map((i) => (
              <li key={i.item_code}>
                <Link to={itemPath(i.item_code)}>{i.item_code}</Link>
                {i.item_name && <span> {i.item_name}</span>}
                <span className="quiet"> · {T.customer.lapsedLine(day(i.last_bought_date), i.previous_invoice_count)}</span>
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </section>
  );
}

/** Revenue per month, each of the last 12 beside the same month a year earlier; the margin roles also
 * see the margin % as a line. */
function MonthsChart({ base, margin }: { base: string; margin: CustomerMargin | undefined }) {
  const months = useApi<RevenueMonth[]>(`${base}/months`);
  return (
    <Loaded state={months}>
      {(all) => {
        if (all.length === 0) return <p className="quiet">{T.customer.monthsNone}</p>;
        const recent = all.slice(-CHART_MONTHS);
        const earlier = all.slice(0, all.length - recent.length).slice(-recent.length);
        const shares = new Map((margin?.months ?? []).map((m) => [m.month, m.margin_share]));
        const marginAt = (i: number) => {
          const s = shares.get(recent[i]?.month ?? "");
          return s == null ? null : Number(s);
        };
        const details = (i: number): Detail[] => {
          const now = recent[i]?.revenue_huf;
          const before = earlier[i]?.revenue_huf;
          const rows: Detail[] = [
            { label: T.customer.monthsRevenue, value: money(now), mark: "main" },
            { label: T.customer.monthsEarlier, value: money(before), mark: "compare" },
          ];
          if (now != null && before != null && Number(before) !== 0) {
            const ratio = (Number(now) - Number(before)) / Math.abs(Number(before));
            rows.push({ label: T.chart.change, value: change(ratio), tone: ratio > 0 ? "up" : ratio < 0 ? "down" : undefined });
          }
          if (margin) rows.push({ label: T.item.salesMargin, value: share(marginAt(i), 1), mark: "line" });
          return rows;
        };
        return (
          <>
            <p className="quiet">{T.customer.monthsRange(monthName(recent[0]?.month ?? ""), monthName(recent[recent.length - 1]?.month ?? ""))}</p>
            <p className="months-total">
              {T.customer.monthsTotal(money(addDecimals(recent.map((m) => m.revenue_huf))),
                                      money(addDecimals(earlier.map((m) => m.revenue_huf))))}
            </p>
            <MonthChart
              caption={T.customer.monthsTitle}
              months={recent.map((m) => m.month)}
              partial={recent.map((m) => m.is_partial)}
              bars={[
                { label: T.customer.monthsEarlier, variant: "compare", values: recent.map((_, i) => (earlier[i] ? Number(earlier[i].revenue_huf) : null)) },
                { label: T.customer.monthsRecent, variant: "main", values: recent.map((m) => Number(m.revenue_huf)) },
              ]}
              barTick={(v) => T.chart.axisMoney(compact(v))}
              line={margin ? { label: T.item.salesMargin, values: recent.map((_, i) => marginAt(i)) } : undefined}
              lineTick={(v) => share(v)}
              details={details}
            />
          </>
        );
      }}
    </Loaded>
  );
}

function MarginSection({ margin }: { margin: LoadedState<CustomerMargin> }) {
  const labels = useWindowLabels();
  return (
    <section className="section section-margin" data-tab="details">
      <h2>{T.customer.margin(labels.span)}</h2>
      <Loaded state={margin}>
        {(m) => (
          <Facts items={[
            [T.customer.marginRevenue, money(m.revenue_in_margin_huf)],
            [T.customer.marginAmount, money(m.margin_huf)],
            [T.customer.marginShare, share(m.margin_share, 1)],
            [T.customer.outsideMargin, money(m.revenue_outside_margin_huf), T.customer.outsideNote],
          ]} />
        )}
      </Loaded>
    </section>
  );
}
