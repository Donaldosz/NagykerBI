// One item: its list price and EUR export price, the previous day's closing stock, the open supplier
// order; its sales per month, substitutes and buyers. The margin roles also see its costs and its
// margin: over the lookup's window, per month (a line on the sales chart) and per buyer.
import { useEffect, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";

import type { Item, ItemBuyer, ItemMargin, SalesMonth, Substitute } from "../api/types";
import { useApi, type Loaded as LoadedState } from "../api/useApi";
import { useAuth } from "../auth";
import { Facts, type Fact } from "../components/Facts";
import { Loaded } from "../components/Loaded";
import { MonthChart, type Detail } from "../components/MonthChart";
import { StockText } from "../components/StockText";
import { Switch } from "../components/Switch";
import { Numbered, Table, type Column } from "../components/Table";
import { useWindowLabels } from "../dateWindow";
import { compact, day, moment, money, quantity, share } from "../format";
import { useRemembered } from "../history";
import { T, errorText } from "../strings";
import { customerPath, itemPath } from "./CustomerPage";

export function ItemPage() {
  const [params] = useSearchParams();
  const code = params.get("kod") ?? "";
  if (!code) return <p className="notice">{T.item.missing}</p>;
  return <ItemView key={code} code={code} />;
}

function ItemView({ code }: { code: string }) {
  const { user } = useAuth();
  const item = useApi<Item>("/item", { code });
  const margin = useApi<ItemMargin>(user?.sees_margin ? "/item/margin" : null, { code });
  const labels = useWindowLabels();
  useEffect(() => { document.title = T.pageTitle(T.item.title(code)); }, [code]);

  return (
    <Loaded state={item} notFound={T.item.notFound}>
      {(i) => {
        const s = i.stock;
        const tracked = s.stock_qty !== null;
        return (
          <article className="item">
            <header className="customer-head">
              <h1>{i.item_code}</h1>
              <p className="item-name">{i.item_name}</p>
              <p className="customer-ids">
                {i.is_placeholder && <span className="tag">{T.item.placeholder}</span>}
                {i.is_active === false && <span className="tag">{T.item.inactive}</span>}
                {i.is_discontinued && <span className="tag tag-alert">{T.item.discontinued}</span>}
              </p>
            </header>
            <section className={user?.sees_margin ? "strip strip-item strip-item-margin" : "strip strip-item"}
                     aria-label={T.item.stock}>
              <div className="strip-cell">
                <h2 className="strip-label">{T.item.stock}</h2>
                {tracked ? (
                  <>
                    <p className="strip-value">{quantity(s.stock_qty)}{i.unit ? ` ${i.unit}` : ""}</p>
                    {s.stock_known_at && <p className="strip-note">{T.item.asOf(moment(s.stock_known_at))}</p>}
                    {s.stock_since && <p className="strip-note">{T.item.since(day(s.stock_since))}</p>}
                  </>
                ) : (
                  <>
                    <p className="strip-value quiet">{T.item.noStock}</p>
                    {s.is_stock_tracked === false && <p className="strip-note">{T.item.notTracked}</p>}
                  </>
                )}
              </div>
              <div className="strip-cell">
                <h2 className="strip-label">{T.item.supplierOrder}</h2>
                {s.free_order_qty !== null && Number(s.free_order_qty) !== 0 ? (
                  <>
                    <p className="strip-value">{quantity(s.free_order_qty)}{i.unit ? ` ${i.unit}` : ""}</p>
                    {s.free_order_since && <p className="strip-note">{T.item.orderSince(day(s.free_order_since))}</p>}
                  </>
                ) : <p className="strip-value quiet">{T.item.noOrder}</p>}
              </div>
              <div className="strip-cell">
                <h2 className="strip-label">{T.item.listHuf}</h2>
                <p className="strip-value">{money(i.list_price_huf)}</p>
                {i.export_price_eur !== null && <p className="strip-note">{T.item.exportEur(money(i.export_price_eur, "EUR"))}</p>}
              </div>
              {user?.sees_margin && (
                <>
                  <MarginCell title={T.item.cost} state={margin}>{(m) => <CostFigures margin={m} />}</MarginCell>
                  <MarginCell title={T.item.margin(labels.span)} state={margin}>
                    {(m) => (m.margin_share !== null ? (
                      <>
                        <p className="strip-value">{share(m.margin_share, 1)}</p>
                        <p className="strip-note">{T.item.marginNote(money(m.margin_huf), money(m.revenue_in_margin_huf))}</p>
                      </>
                    ) : <p className="strip-value quiet">{T.item.noMargin}</p>)}
                  </MarginCell>
                </>
              )}
            </section>
            <section className="section">
              <Facts items={[
                [T.item.group, i.main_group_name],
                [T.item.deliveryDays, i.delivery_days === null ? null : T.item.days(i.delivery_days)],
                ...(i.former_codes.length ? [[T.item.formerCodes, i.former_codes.join(", ")] as Fact] : []),
              ]} />
            </section>
            <SalesSection code={code} unit={i.unit} margin={margin.data} />
            <SubstitutesSection code={code} />
            <BuyersSection code={code} margin={margin.data} />
          </article>
        );
      }}
    </Loaded>
  );
}

/** A strip cell of the margin roles: its figures once /item/margin has answered. */
function MarginCell({ title, state, children }: {
  title: string; state: LoadedState<ItemMargin>; children: (margin: ItemMargin) => ReactNode;
}) {
  return (
    <div className="strip-cell">
      <h2 className="strip-label">{title}</h2>
      {state.error ? <p className="strip-note">{errorText(state.error.code)}</p>
        : state.data ? children(state.data) : <p className="strip-note">{T.loading}</p>}
    </div>
  );
}

function CostFigures({ margin: m }: { margin: ItemMargin }) {
  return (
    <>
      {m.weighted_average_cost !== null ? (
        <>
          <p className="strip-value">{money(m.weighted_average_cost)}</p>
          <p className="strip-note">{T.item.costAverage(day(m.cost_since))}</p>
          {m.last_purchase_price !== null && (
            <p className="strip-note">{T.item.costLast(money(m.last_purchase_price), day(m.last_purchase_since))}</p>
          )}
        </>
      ) : m.last_purchase_price !== null ? (
        <>
          <p className="strip-value">{money(m.last_purchase_price)}</p>
          <p className="strip-note">{T.item.costLastOnly}</p>
        </>
      ) : <p className="strip-value quiet">{T.item.noCost}</p>}
      {m.list_margin_share !== null && <p className="strip-note">{T.item.listMargin(share(m.list_margin_share, 1))}</p>}
    </>
  );
}

/** Quantity per month; the margin roles also see the margin % of each month as a line. */
function SalesSection({ code, unit, margin }: { code: string; unit: string | null; margin: ItemMargin | undefined }) {
  const months = useApi<SalesMonth[]>("/item/months", { code });
  return (
    <section className="section">
      <h2>{T.item.sales}</h2>
      <Loaded state={months}>
        {(all) => {
          if (all.length === 0) return <p className="quiet">{T.item.noSales}</p>;
          const shares = new Map((margin?.months ?? []).map((m) => [m.month, m.margin_share]));
          const marginAt = (i: number) => {
            const s = shares.get(all[i]?.month ?? "");
            return s == null ? null : Number(s);
          };
          const label = unit ? T.item.salesQuantity(unit) : T.col.quantity;
          const details = (i: number): Detail[] => {
            const m = all[i];
            const rows: Detail[] = [
              { label, value: `${quantity(m?.quantity)}${unit ? ` ${unit}` : ""}`, mark: "main" },
              { label: T.item.salesRevenue, value: money(m?.revenue_huf) },
            ];
            if (margin) rows.push({ label: T.item.salesMargin, value: share(marginAt(i), 1), mark: "line" });
            return rows;
          };
          return (
            <MonthChart
              caption={T.item.sales}
              months={all.map((m) => m.month)}
              partial={all.map((m) => m.is_partial)}
              bars={[{ label, variant: "main", values: all.map((m) => Number(m.quantity)) }]}
              barTick={(v) => compact(v)}
              line={margin ? { label: T.item.salesMargin, values: all.map((_, i) => marginAt(i)) } : undefined}
              lineTick={(v) => share(v)}
              details={details}
            />
          );
        }}
      </Loaded>
    </section>
  );
}

function SubstitutesSection({ code }: { code: string }) {
  const substitutes = useApi<Substitute[]>("/item/substitutes", { code });
  if (!substitutes.error && !substitutes.data?.length) return null;     // no substitutes: no section
  return (
    <section className="section">
      <h2>{T.item.substitutes}</h2>
      <Loaded state={substitutes}>
        {(rows) => (
          <Table<Substitute>
            rows={rows}
            rowKey={(r) => r.item_code}
            empty=""
            columns={[
              { header: T.col.item, cell: (r) => <Link to={itemPath(r.item_code)}>{r.item_code}</Link> },
              { header: T.col.name, wrap: true, cell: (r) => r.item_name },
              { header: T.col.stock, numeric: true, cell: (r) => <StockText stock={r.stock} unit={r.unit} /> },
              { header: T.col.listPrice, numeric: true, cell: (r) => money(r.list_price_huf) },
            ]}
          />
        )}
      </Loaded>
    </section>
  );
}

/** Who buys the item, by number of invoices or by quantity; the margin roles also see each one's margin. */
function BuyersSection({ code, margin }: { code: string; margin: ItemMargin | undefined }) {
  const [by, setBy] = useRemembered<"invoices" | "quantity">("buyersBy", "invoices");
  const buyers = useApi<ItemBuyer[]>("/item/customers", { code, by });
  const labels = useWindowLabels();
  const byPartner = new Map((margin?.buyers ?? []).map((b) => [b.partner_code, b]));
  const marginColumns: Column<ItemBuyer>[] = margin ? [
    { header: T.col.margin, numeric: true, cell: (r) => money(byPartner.get(r.partner_code)?.margin_huf) },
    { header: T.col.marginShare, numeric: true, cell: (r) => share(byPartner.get(r.partner_code)?.margin_share, 1) },
  ] : [];
  return (
    <section className="section">
      <div className="section-head">
        <h2>{T.item.buyers(labels.span)}</h2>
        <Switch label={T.item.buyers(labels.span)} value={by} onChange={setBy} choices={[
          { value: "invoices", label: T.item.byInvoices },
          { value: "quantity", label: T.item.byQuantity },
        ]} />
      </div>
      <Loaded state={buyers}>
        {(rows) => (
          <Table<ItemBuyer>
            rows={rows}
            rowKey={(r) => r.partner_code}
            empty={T.item.noBuyers(labels.spanIn)}
            columns={[
              {
                header: T.col.customer,
                wrap: true,
                cell: (r) => (
                  <Numbered n={by === "invoices" ? r.rank_by_invoices : r.rank_by_quantity}>
                    <Link to={customerPath(r.partner_code)}>{r.customer_name ?? r.partner_code}</Link>
                  </Numbered>
                ),
              },
              { header: T.col.count, numeric: true, cell: (r) => r.invoice_count },
              { header: T.col.quantity, numeric: true, cell: (r) => `${quantity(r.quantity)}${r.unit ? ` ${r.unit}` : ""}` },
              { header: T.col.lastBought, cell: (r) => day(r.last_bought_date) },
              { header: T.col.lastPrice, numeric: true, cell: (r) => money(r.last_net_unit_price, r.last_currency) },
              ...marginColumns,
            ]}
          />
        )}
      </Loaded>
    </section>
  );
}
