// Settings of the lookup's pages. The Hungarian texts are in strings.ts.

// ── Config ──────────────────────────────────────────────────────────────
export const API_PREFIX = "/api/v1";
export const CSRF_HEADER = "X-Requested-With";      // api/config.py: CSRF_HEADER, CSRF_VALUE
export const CSRF_VALUE = "bi-lookup";
export const LOCALE = "hu-HU";
export const TIME_ZONE = "Europe/Budapest";
export const SEARCH_MIN_CHARS = 2;                  // api/config.py: SEARCH_MIN (fewer is refused)
export const SEARCH_LIMIT = 20;                     // api/config.py: SEARCH_LIMIT (hits per search)
export const SEARCH_DELAY_MS = 250;                 // wait after the last keystroke before searching
export const SEARCH_SHORTCUT = "/";                 // focuses the search box from anywhere
export const INVOICE_PAGE_SIZE = 10;                 // newest invoices on the customer page, then pages
export const FRESHNESS_REFRESH_MS = 10 * 60 * 1000; // how often the stale-data warning is rechecked
export const PASSWORD_MIN = 15;                     // api/config.py: PASSWORD_MIN (shown as a hint)
export const PARTNER_CODE = /^[0-9A-Za-z]{1,20}$/;  // api/routes/customers.py: PartnerCode
// ────────────────────────────────────────────────────────────────────────
