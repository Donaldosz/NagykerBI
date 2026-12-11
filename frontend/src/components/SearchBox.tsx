// The search in the top bar: customers or items, results while typing, keyboard first.
// Follows the WAI-ARIA combobox pattern (a text box with a list box): ↑ ↓ move, Enter opens,
// Esc closes the list (a second Esc clears the box), "/" anywhere puts the cursor here.
// The search text stays in this component: it is never put in the page address.
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";

import { ApiError, apiGet } from "../api/client";
import type { CustomerHit, ItemHit } from "../api/types";
import { SEARCH_DELAY_MS, SEARCH_LIMIT, SEARCH_MIN_CHARS, SEARCH_SHORTCUT } from "../config";
import { day, money } from "../format";
import { T, errorText } from "../strings";
import { StockText } from "./StockText";

type Mode = "customers" | "items";
type Hit = { kind: "customer"; hit: CustomerHit } | { kind: "item"; hit: ItemHit };

function hitKey(h: Hit): string {
  return h.kind === "customer" ? `c-${h.hit.partner_code}` : `i-${h.hit.item_code}`;
}

function hitPath(h: Hit): string {
  return h.kind === "customer"
    ? `/vevo/${encodeURIComponent(h.hit.partner_code)}`
    : `/cikk?${new URLSearchParams({ kod: h.hit.item_code })}`;
}

function isTyping(target: EventTarget | null): boolean {
  return target instanceof HTMLElement
    && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
}

export function SearchBox() {
  const navigate = useNavigate();
  const listId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<Mode>("customers");
  const [text, setText] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);

  // "/" from anywhere on the page
  useEffect(() => {
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.key === SEARCH_SHORTCUT && !event.ctrlKey && !event.metaKey && !event.altKey && !isTyping(event.target)) {
        event.preventDefault();
        input.current?.focus();
        input.current?.select();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  // search a moment after the last keystroke; a newer search cancels the older one
  useEffect(() => {
    const query = text.trim();
    setActive(-1);
    if (query.length < SEARCH_MIN_CHARS) {
      setHits(null);
      setError(null);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      const request = mode === "customers"
        ? apiGet<CustomerHit[]>("/customers", { q: query }, controller.signal)
            .then((rows) => rows.map((hit): Hit => ({ kind: "customer", hit })))
        : apiGet<ItemHit[]>("/items", { q: query }, controller.signal)
            .then((rows) => rows.map((hit): Hit => ({ kind: "item", hit })));
      request
        .then((rows) => { setHits(rows); setError(null); })
        .catch((cause: unknown) => {
          if (controller.signal.aborted) return;
          setHits(null);
          setError(errorText(cause instanceof ApiError ? cause.code : "error"));
        });
    }, SEARCH_DELAY_MS);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [text, mode]);

  function choose(hit: Hit) {           // the box empties for the next search; on a phone the keyboard closes
    setOpen(false);
    setActive(-1);
    setText("");
    input.current?.blur();
    navigate(hitPath(hit));
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    const count = hits?.length ?? 0;
    if (event.key === "ArrowDown" && count) {
      event.preventDefault();
      setOpen(true);
      setActive((i) => (i + 1) % count);
    } else if (event.key === "ArrowUp" && count) {
      event.preventDefault();
      setOpen(true);
      setActive((i) => (i <= 0 ? count - 1 : i - 1));
    } else if (event.key === "Enter" && hits) {
      const chosen = hits[active] ?? (count === 1 ? hits[0] : undefined);
      if (chosen) {
        event.preventDefault();
        choose(chosen);
      }
    } else if (event.key === "Escape") {
      if (open) setOpen(false);
      else setText("");
    }
  }

  const query = text.trim();
  const showList = open && query.length > 0;
  const status = query.length < SEARCH_MIN_CHARS ? T.search.tooShort(SEARCH_MIN_CHARS)
    : error ?? (hits === null ? T.loading : hits.length === 0 ? T.search.none
      : hits.length >= SEARCH_LIMIT ? T.search.limited(SEARCH_LIMIT) : T.search.count(hits.length));

  return (
    <div className="search" role="search">
      <div className="search-modes" role="group" aria-label={T.bar.modeLabel}>
        {(["customers", "items"] as const).map((m) => (
          <button key={m} type="button" aria-pressed={mode === m} className="search-mode"
                  onClick={() => { setMode(m); setOpen(true); input.current?.focus(); }}>
            {m === "customers" ? T.bar.customers : T.bar.items}
          </button>
        ))}
      </div>
      <div className="search-field">
        <input
          ref={input}
          type="search"
          role="combobox"
          aria-label={mode === "customers" ? T.bar.searchCustomers : T.bar.searchItems}
          aria-autocomplete="list"
          aria-expanded={showList}
          aria-controls={listId}
          aria-activedescendant={showList && active >= 0 ? `${listId}-${active}` : undefined}
          placeholder={mode === "customers" ? T.bar.searchCustomers : T.bar.searchItems}
          title={T.bar.shortcut}
          autoComplete="off"
          spellCheck={false}
          value={text}
          onChange={(e) => { setText(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKeyDown}
        />
        <div className={showList ? "search-panel" : "search-panel hidden"}>
          <p className="search-status" aria-live="polite">{status}</p>
          <ul id={listId} role="listbox" aria-label={status} className="search-list">
            {(hits ?? []).map((h, i) => (
              <li
                key={hitKey(h)}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                className={i === active ? "search-hit active" : "search-hit"}
                onMouseDown={(e) => e.preventDefault()}   // keep the focus in the box
                onMouseEnter={() => setActive(i)}
                onClick={() => choose(h)}
              >
                {h.kind === "customer" ? <CustomerHitRow hit={h.hit} /> : <ItemHitRow hit={h.hit} />}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

function CustomerHitRow({ hit }: { hit: CustomerHit }) {
  const place = [hit.zipcode, hit.city].filter(Boolean).join(" ");
  return (
    <>
      <span className="hit-main">
        <span className="hit-name">{hit.customer_name ?? hit.partner_code}</span>
        <span className="hit-code">{hit.partner_code}</span>
      </span>
      <span className="hit-detail">
        {place && <span>{place}</span>}
        {hit.group_name && <span>{hit.group_name}</span>}
        <span>{hit.last_invoice_date ? `${T.search.lastInvoice} ${day(hit.last_invoice_date)}` : T.search.noInvoice}</span>
        {hit.is_placeholder && <span className="tag">{T.search.placeholder}</span>}
        {hit.in_latest_full_export === false && <span className="tag">{T.search.notInExport}</span>}
      </span>
    </>
  );
}

function ItemHitRow({ hit }: { hit: ItemHit }) {
  return (
    <>
      <span className="hit-main">
        <span className="hit-name">{hit.item_code}</span>
        <span className="hit-text">{hit.item_name}</span>
      </span>
      <span className="hit-detail">
        {hit.main_group_name && <span>{hit.main_group_name}</span>}
        <span>{T.search.listPrice} {money(hit.list_price_huf)}</span>
        <span><StockText stock={{ stock_qty: hit.stock_qty, stock_known_at: null }} unit={hit.unit} /></span>
      </span>
    </>
  );
}
