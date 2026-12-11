"""Response times of the lookup API, per endpoint: p50, p95 and max over N requests, one client or
several at once (requirement N1: p95 under 2 s on 10× data; our own target 300 ms).

Runs against a running API (python -m api) as a real user. Each request is timed on the client,
so the numbers include HTTP and JSON, as a browser would see them. The API limits requests per user
per minute: for a benchmark start it with a high limit ($env:API_RATE_LIMIT = "100000").

Usage:
  python -m tools.api_bench --user bench --customer 01001 --invoice "VSz-2026/00101" --item "VSR 1/4"
                            [--query kov --item-query pu6 --n 50 --parallel 1 --url http://127.0.0.1:8000]
The password is asked for (or API_BENCH_PASSWORD). Use an account without a temporary password.
"""
from __future__ import annotations

import argparse
import getpass
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx2

from api.config import CSRF_HEADER, CSRF_VALUE, SESSION_COOKIE

# ── Config ──────────────────────────────────────────────────────────────
PREFIX = "/api/v1"
TIMEOUT = 30.0
MSG_LOGIN_FAILED = "login failed: {status} {body}"
MSG_RATE_LIMITED = ("{n} requests were refused with 429 (the request limit): restart the API with a "
                    "higher API_RATE_LIMIT for the benchmark")
HEADER = f"{'endpoint':<32} {'n':>5} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8} {'errors':>7}"
# ────────────────────────────────────────────────────────────────────────


def percentile(values: list[float], share: float) -> float:
    """Nearest-rank percentile: p95 of 20 values is the 19th smallest."""
    ordered = sorted(values)
    return ordered[max(1, math.ceil(share * len(ordered))) - 1]


def endpoints(args) -> list[tuple[str, str, dict]]:
    return [(name, path, params) for name, path, params, needed in [
        ("customers?q=", "/customers", {"q": args.query}, args.query),
        ("customers/{code}", f"/customers/{args.customer}", {}, args.customer),
        ("customers/{code}/open-items", f"/customers/{args.customer}/open-items", {}, args.customer),
        ("customers/{code}/invoices", f"/customers/{args.customer}/invoices", {}, args.customer),
        ("customers/{code}/top-items", f"/customers/{args.customer}/top-items", {}, args.customer),
        ("customers/{code}/months", f"/customers/{args.customer}/months", {}, args.customer),
        ("customers/{code}/lapsed-items", f"/customers/{args.customer}/lapsed-items", {}, args.customer),
        ("invoice?number=", "/invoice", {"number": args.invoice}, args.invoice),
        ("items?q=", "/items", {"q": args.item_query}, args.item_query),
        ("item?code=", "/item", {"code": args.item}, args.item),
        ("item/substitutes?code=", "/item/substitutes", {"code": args.item}, args.item),
        ("item/months?code=", "/item/months", {"code": args.item}, args.item),
        ("item/customers?code=", "/item/customers", {"code": args.item}, args.item),
        ("freshness", "/freshness", {}, True),
    ] if needed]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.api_bench", description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--user", required=True)
    parser.add_argument("--customer", help="a partner code (as stored: pseudonymised in the university phase)")
    parser.add_argument("--invoice", help="an invoice number")
    parser.add_argument("--item", help="an item code")
    parser.add_argument("--query", default="kft", help="a customer search")
    parser.add_argument("--item-query", default="pu", help="an item search")
    parser.add_argument("--n", type=int, default=50, help="requests per endpoint")
    parser.add_argument("--parallel", type=int, default=1, help="clients at the same time")
    args = parser.parse_args(argv)
    url = args.url.rstrip("/")
    password = os.environ.get("API_BENCH_PASSWORD") or getpass.getpass(f"password of {args.user}: ")

    with httpx2.Client(base_url=url + PREFIX, timeout=TIMEOUT) as client:
        login = client.post("/auth/login", json={"username": args.user, "password": password},
                            headers={CSRF_HEADER: CSRF_VALUE, "Origin": url})
        if login.status_code != 200:
            raise SystemExit(MSG_LOGIN_FAILED.format(status=login.status_code, body=login.text))
        # the cookie is Secure: over plain http a cookie jar would not send it back, so send it by hand
        cookie = {"Cookie": f"{SESSION_COOKIE}={login.cookies.get(SESSION_COOKIE)}"}

        def one(path: str, params: dict) -> tuple[float, int]:
            started = time.perf_counter()
            status = client.get(path, params=params, headers=cookie).status_code
            return (time.perf_counter() - started) * 1000, status

        print(f"{url}, {args.n} requests per endpoint, {args.parallel} at a time")
        print(HEADER)
        refused = 0
        with ThreadPoolExecutor(max_workers=args.parallel) as pool:
            for name, path, params in endpoints(args):
                results = list(pool.map(lambda _: one(path, params), range(args.n)))
                times = [ms for ms, status in results if status == 200]
                errors = sum(1 for _, status in results if status != 200)
                refused += sum(1 for _, status in results if status == 429)
                if times:
                    print(f"{name:<32} {len(results):>5} {percentile(times, 0.50):>8.1f} {percentile(times, 0.95):>8.1f} "
                          f"{max(times):>8.1f} {errors:>7}")
                else:
                    print(f"{name:<32} {len(results):>5} {'-':>8} {'-':>8} {'-':>8} {errors:>7}")
        client.post("/auth/logout", headers={**cookie, CSRF_HEADER: CSRF_VALUE, "Origin": url})
    if refused:
        print(MSG_RATE_LIMITED.format(n=refused))
    return 0


if __name__ == "__main__":
    sys.exit(main())
