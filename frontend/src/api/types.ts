// The API's response types, generated from frontend/openapi.json (npm run types → schema.d.ts, not
// committed). A page that reads a field the API does not send fails the build.
import type { components } from "./schema";

type S = components["schemas"];

export type UserOut = S["UserOut"];
export type SourceFreshness = S["SourceFreshness"];
export type DateWindow = S["DateWindow"];
export type CustomerHit = S["CustomerHit"];
export type Customer = S["Customer"];
export type Contact = S["Contact"];
export type Balance = S["Balance"];
export type CustomerMargin = S["CustomerMargin"];
export type OpenItems = S["OpenItems"];
export type OpenItem = S["OpenItem"];
export type InvoicePage = S["InvoicePage"];
export type InvoiceSummary = S["InvoiceSummary"];
export type Invoice = S["Invoice"];
export type InvoiceLine = S["InvoiceLine"];
export type LineMargin = S["LineMargin"];
export type TopItem = S["TopItem"];
export type Stock = S["Stock"];
export type ItemHit = S["ItemHit"];
export type Item = S["Item"];
export type Substitute = S["Substitute"];
export type SalesMonth = S["SalesMonth"];
export type ItemBuyer = S["ItemBuyer"];
export type ItemMargin = S["ItemMargin"];
export type MarginMonth = S["MarginMonth"];
export type RevenueMonth = S["RevenueMonth"];
export type LapsedItem = S["LapsedItem"];
