"""The customer lookup's API, against Postgres: needs BI_TEST_DSN (see test_db in tests/conftest.py).

The lookup scenario of test_dbt_lookup.py is built once for the module; every test gets a fresh app
with its own clock and request limit. The app reaches the database as the test DSN's owner with SET
ROLE lookup_api / lookup_api_margin / lookup_app, so PostgreSQL applies exactly those users' rights,
while the tests never change their passwords: roles belong to the whole server, which may also
serve the development database.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from argon2 import PasswordHasher
from psycopg.conninfo import make_conninfo

from api.config import DB_USERS, SESSION_COOKIE, Settings
from api.security import hash_password
from tests.conftest import TEST_SETTINGS, check_role_access, copy_fixture, empty_test_db, make_pseudo
from tests.test_dbt_lookup import build_lookup_scenario

pytest.importorskip("fastapi")

ORIGIN = "https://testserver"
CSRF = {"X-Requested-With": "bi-lookup", "Origin": ORIGIN}
API = "/api/v1"
PASSWORD = "egy hosszú teszt jelmondat"                 # the known password of the ready accounts
USERS = {"anna": ("Teszt Anna", "staff"), "bela": ("Teszt Béla", "management"),
         "dora": ("Teszt Dóra", "staff"), "emil": ("Teszt Emil", "staff")}


@dataclass
class Scenario:
    conn: object
    pseudo: object
    alfa: str            # Alfa Tesztelő's pseudonymised partner code (01001)
    invoice: str         # VGy-2026/00106, pseudonymised


class Clock:
    def __init__(self):
        self.now = datetime.now(timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    pytest.importorskip("dbt.cli.main")
    with pytest.MonkeyPatch.context() as mp, empty_test_db(mp) as conn:
        folder = tmp_path_factory.mktemp("api")
        mp.setenv("DATA_DIR", str(folder / "data"))
        pseudo = make_pseudo()
        build_lookup_scenario(copy_fixture(folder), folder, pseudo, conn, mp)
        for username, (name, role) in USERS.items():
            conn.execute("""insert into app.user_account (username, display_name, role, password_hash, must_change_password)
                            values (%s, %s, %s, %s, false)""", (username, name, role, hash_password(PASSWORD)))
        yield Scenario(conn, pseudo, pseudo.partner_code("01001"),
                       pseudo.document_number("VGy-2026/00106", whole=True))


def make_settings(**changes) -> Settings:
    dsn = os.environ["BI_TEST_DSN"]
    settings = Settings(dsn={pool: make_conninfo(dsn, options=f"-c role={user}") for pool, (user, _) in DB_USERS.items()},
                        origins=(ORIGIN,), clock=Clock())
    for key, value in changes.items():
        setattr(settings, key, value)
    return settings


@pytest.fixture
def app(scenario):
    from api.main import create_app
    return create_app(make_settings())


@pytest.fixture
def client(app):
    from starlette.testclient import TestClient
    with TestClient(app, base_url=ORIGIN) as c:
        yield c


def login(client, username: str, password: str = PASSWORD):
    return client.post(f"{API}/auth/login", json={"username": username, "password": password}, headers=CSRF)


def keys(value) -> set[str]:
    """Every key anywhere in a JSON value."""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


# ── access ──

def test_every_route_needs_a_session(app, client, scenario):
    """The inventory is the OpenAPI description FastAPI generates from the routes themselves, so a
    new route is checked without being listed here."""
    public = {("post", f"{API}/auth/login"), ("get", f"{API}/health")}
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            if (method, path) in public:
                continue
            response = client.request(method, path.replace("{code}", scenario.alfa), headers=CSRF)
            assert (response.status_code, response.json()) == (401, {"error": "not_logged_in"}), (method, path)
            checked += 1
    assert checked == 21
    assert client.get(f"{API}/health").json() == {"status": "ok"}
    check_role_access(scenario.conn)          # lookup_app reads app, and only app


def test_login_session_and_logout(client):
    response = login(client, "anna")
    assert response.status_code == 200
    assert response.json() == {"username": "anna", "display_name": "Teszt Anna", "role": "staff",
                                "sees_margin": False, "must_change_password": False}
    cookie = response.headers["set-cookie"]
    assert SESSION_COOKIE in cookie and all(f in cookie.lower() for f in ("httponly", "secure", "samesite=strict"))
    token = client.cookies[SESSION_COOKIE]
    assert client.get(f"{API}/auth/me").status_code == 200
    assert client.post(f"{API}/auth/logout", headers=CSRF).status_code == 204
    # the old token is dead on the server, not just forgotten by the browser
    use_token(client, token)
    assert client.get(f"{API}/auth/me").json() == {"error": "not_logged_in"}


def test_wrong_password_and_unknown_user_look_the_same(client, scenario):
    wrong, unknown = login(client, "anna", "nem ez a jelszó, de elég hosszú"), login(client, "nincsilyen", PASSWORD)
    assert (wrong.status_code, wrong.json()) == (unknown.status_code, unknown.json()) == (
        401, {"error": "invalid_credentials"})
    rows = scenario.conn.execute("""select u.username from app.access_log l left join app.user_account u using (user_id)
                                    where l.action = 'login_failed' order by l.log_id desc limit 2""").fetchall()
    assert sorted(r[0] or "" for r in rows) == ["", "anna"]


def test_login_throttling(app, scenario):
    from starlette.testclient import TestClient
    clock = app.state.settings.clock
    with TestClient(app, base_url=ORIGIN) as client:
        for _ in range(10):
            assert login(client, "dora", "rossz jelszó, de hosszú").status_code == 401
        # the account waits, even with the right password
        assert (login(client, "dora").status_code, login(client, "dora").json()) == (429, {"error": "too_many_attempts"})
        clock.advance(minutes=16)
        assert login(client, "dora").status_code == 200
    # an address with too many failures waits too, whatever the account
    with TestClient(app, base_url=ORIGIN, client=("10.9.8.7", 50000)) as client:
        for n in range(30):
            assert login(client, f"nobody{n}", "rossz jelszó, de hosszú").status_code == 401
        assert login(client, "emil").status_code == 429
    assert scenario.conn.execute("select count(*) from app.access_log where ip = '10.9.8.7'").fetchone()[0] == 30


def test_session_timeouts(app, client):
    clock = app.state.settings.clock
    assert login(client, "anna").status_code == 200
    for _ in range(3):                                    # in use: never idle for 30 minutes
        clock.advance(minutes=29)
        assert client.get(f"{API}/auth/me").status_code == 200
    clock.advance(minutes=31)                             # idle
    assert client.get(f"{API}/auth/me").json() == {"error": "session_expired"}
    assert login(client, "anna").status_code == 200
    for _ in range(21):                                   # in use all day: ends after 10 h anyway (21 × 29 min)
        clock.advance(minutes=29)
        response = client.get(f"{API}/auth/me")
    assert response.json() == {"error": "session_expired"}


def use_token(client, token: str) -> None:
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE, token)


def test_temporary_password_must_be_changed(client, scenario):
    from tools.lookup_users import create
    temporary = create(scenario.conn, "cili", "Teszt Cili", "staff")
    assert login(client, "cili", temporary).status_code == 200
    other_session = client.cookies[SESSION_COOKIE]          # e.g. another browser
    response = login(client, "cili", temporary)
    assert response.json()["must_change_password"] is True
    assert client.get(f"{API}/customers", params={"q": "partner"}).json() == {"error": "password_change_required"}
    assert client.get(f"{API}/auth/me").status_code == 200

    def change(current: str, new: str):
        return client.post(f"{API}/auth/password", json={"current_password": current, "new_password": new},
                           headers=CSRF)
    assert change(temporary, "rövid").json() == {"error": "password_too_short"}
    assert change(temporary, "cili jelszava hosszú").json() == {"error": "password_too_predictable"}
    assert change(temporary, "aaaaaaaaaaaaaaaaaaaa").json() == {"error": "password_too_predictable"}
    assert change("nem ez", "egy egészen új jelmondat").json() == {"error": "wrong_password"}
    assert change(temporary, "egy egészen új jelmondat").status_code == 204
    assert client.get(f"{API}/customers", params={"q": "partner"}).status_code == 200
    # every other session of the user ended with the change
    use_token(client, other_session)
    assert client.get(f"{API}/auth/me").json() == {"error": "not_logged_in"}


def test_state_changes_need_our_own_page(client):
    plain = client.post(f"{API}/auth/login", json={"username": "anna", "password": PASSWORD})
    other = client.post(f"{API}/auth/login", json={"username": "anna", "password": PASSWORD},
                        headers={**CSRF, "Origin": "https://evil.example"})
    assert (plain.status_code, plain.json()) == (other.status_code, other.json()) == (403, {"error": "csrf"})
    assert login(client, "anna").status_code == 200
    assert client.post(f"{API}/auth/logout").json() == {"error": "csrf"}


def test_request_limit(scenario):
    from starlette.testclient import TestClient

    from api.main import create_app
    with TestClient(create_app(make_settings(rate_limit=5)), base_url=ORIGIN) as client:
        assert login(client, "anna").status_code == 200
        statuses = [client.get(f"{API}/auth/me").status_code for _ in range(6)]
    assert statuses == [200] * 5 + [429]


def test_old_hash_settings_are_upgraded_at_login(client, scenario):
    weak = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(PASSWORD)
    scenario.conn.execute("update app.user_account set password_hash = %s where username = 'emil'", (weak,))
    assert login(client, "emil").status_code == 200
    stored = scenario.conn.execute("select password_hash from app.user_account where username = 'emil'").fetchone()[0]
    assert stored != weak and "m=65536,t=3,p=4" in stored


# ── data ──

def test_staff_never_receive_costs_or_margins(client, scenario):
    assert login(client, "anna").status_code == 200
    item = scenario.conn.execute("select item_code from lookup.item order by item_code limit 1").fetchone()[0]
    answers = [client.get(f"{API}{path}", params=params) for path, params in [
        ("/customers", {"q": "partner"}), (f"/customers/{scenario.alfa}", {}),
        (f"/customers/{scenario.alfa}/open-items", {}), (f"/customers/{scenario.alfa}/invoices", {}),
        (f"/customers/{scenario.alfa}/top-items", {"by": "invoices"}), (f"/customers/{scenario.alfa}/top-items", {"by": "revenue"}),
        (f"/customers/{scenario.alfa}/months", {}), (f"/customers/{scenario.alfa}/lapsed-items", {}),
        ("/invoice", {"number": scenario.invoice}), ("/items", {"q": "cikk"}), ("/item", {"code": item}),
        ("/item/substitutes", {"code": item}), ("/item/months", {"code": item}),
        ("/item/customers", {"code": item, "by": "invoices"}), ("/item/customers", {"code": item, "by": "quantity"}),
        ("/freshness", {}), ("/date-window", {})]]
    assert all(a.status_code == 200 for a in answers), [a.json() for a in answers if a.status_code != 200]
    assert not {k for a in answers for k in keys(a.json()) if "cost" in k or "margin" in k}
    assert client.get(f"{API}/customers/{scenario.alfa}/margin").json() == {"error": "forbidden"}
    assert client.get(f"{API}/invoice/margin", params={"number": scenario.invoice}).json() == {"error": "forbidden"}
    assert client.get(f"{API}/item/margin", params={"code": item}).json() == {"error": "forbidden"}


def test_margin_roles_get_costs_and_margins(client, scenario):
    assert login(client, "bela").json()["sees_margin"] is True
    lines = client.get(f"{API}/invoice", params={"number": scenario.invoice}).json()["lines"]
    margins = client.get(f"{API}/invoice/margin", params={"number": scenario.invoice}).json()
    assert [m["line_no"] for m in margins] == [line["line_no"] for line in lines]
    assert {"cost_huf", "margin_huf", "margin_share"} <= set(margins[0])
    customer = client.get(f"{API}/customers/{scenario.alfa}/margin").json()
    assert set(customer) == {"revenue_in_margin_huf", "margin_huf", "margin_share", "revenue_outside_margin_huf", "months"}
    months = {m["month"] for m in client.get(f"{API}/customers/{scenario.alfa}/months").json()}
    assert customer["months"] and {m["month"] for m in customer["months"]} <= months
    # an item's costs and margin; its buyers' margins are the buyers of /item/customers
    item = scenario.pseudo.item_code("431 MLL")
    margin = client.get(f"{API}/item/margin", params={"code": item}).json()
    assert margin["margin_share"] is not None and margin["months"]
    buyers = {b["partner_code"] for by in ("invoices", "quantity")
              for b in client.get(f"{API}/item/customers", params={"code": item, "by": by}).json()}
    assert {b["partner_code"] for b in margin["buyers"]} == buyers
    unknown = client.get(f"{API}/item/margin", params={"code": "nincs ilyen"}).json()
    assert unknown["margin_share"] is None and unknown["months"] == [] and unknown["buyers"] == []


def test_customer_page_and_access_log(client, scenario):
    assert login(client, "anna").status_code == 200
    page = client.get(f"{API}/customers/{scenario.alfa}").json()
    assert page["partner_code"] == scenario.alfa and page["payment_term_days"] == 30
    assert [(c["is_default"], c["is_finance_contact"]) for c in page["contacts"]] == [(True, False), (False, True)]
    assert [b["currency"] for b in page["balances"]] == ["HUF"]
    assert isinstance(page["balances"][0]["open_amount"], str)           # amounts are exact decimal strings
    assert page["payment_score"]["payment_rating"] == "too_few"
    open_items = client.get(f"{API}/customers/{scenario.alfa}/open-items").json()
    assert [i["aging_bucket"] for i in open_items["items"]] == ["1_30"] and open_items["payments_known_until"]
    by_revenue = client.get(f"{API}/customers/{scenario.alfa}/top-items", params={"by": "revenue"}).json()
    assert [t["rank_by_revenue"] for t in by_revenue] == [1, 2, 3, 4] and "stock_qty" in by_revenue[0]["stock"]
    assert client.get(f"{API}/customers/99999").json() == {"error": "not_found"}
    client.get(f"{API}/customers", params={"q": "zzqqyy"})
    assert client.get(f"{API}/invoice", params={"number": scenario.invoice}).status_code == 200
    log = scenario.conn.execute("""select action, object_key from app.access_log l join app.user_account u using (user_id)
                                   where u.username = 'anna' and action in ('customer_open', 'invoice_open')
                                   order by log_id desc limit 2""").fetchall()
    assert log == [("invoice_open", scenario.invoice), ("customer_open", scenario.alfa)]
    # what was searched is stored nowhere
    assert scenario.conn.execute("select count(*) from app.access_log where object_key like '%%zzqqyy%%'").fetchone()[0] == 0


def test_item_and_customer_sections(client, scenario):
    """The sections the item page and the customer page add: buyers, months, substitutes, lapsed items,
    and the customer's name on the invoice."""
    assert login(client, "anna").status_code == 200
    invoice = client.get(f"{API}/invoice", params={"number": scenario.invoice}).json()
    name = scenario.conn.execute("select customer_name from lookup.customer where partner_code = %s",
                                 (scenario.alfa,)).fetchone()[0]
    assert invoice["invoice"]["partner_code"] == scenario.alfa and invoice["customer_name"] == name
    assert all(line["product_code"] == line["item_code"] for line in invoice["lines"])    # no renames here
    # 431 MLL: bought by Alfa on three invoices (00101, its copy 00108, 00106); the storno pair of 00003 is no sale
    item = scenario.pseudo.item_code("431 MLL")
    buyers = client.get(f"{API}/item/customers", params={"code": item}).json()
    assert [(b["partner_code"], b["customer_name"], b["rank_by_invoices"], b["invoice_count"]) for b in buyers] == [
        (scenario.alfa, name, 1, 3)]
    assert client.get(f"{API}/item/customers", params={"code": item, "by": "revenue"}).json()["error"] == "invalid_request"
    months = client.get(f"{API}/item/months", params={"code": item}).json()
    assert len(months) == 12 and [m["month"] for m in months] == sorted(m["month"] for m in months)
    assert sum(Decimal(m["quantity"]) for m in months) == Decimal(buyers[0]["quantity"])
    assert [m["is_partial"] for m in months[:-1]] == [False] * 11
    assert client.get(f"{API}/item/substitutes", params={"code": item}).json() == []     # no item file loaded
    for path in ("/item/months", "/item/customers", "/item/substitutes"):                # an unknown item: nothing
        assert client.get(f"{API}{path}", params={"code": "nincs ilyen"}).json() == []
    revenue = client.get(f"{API}/customers/{scenario.alfa}/months").json()
    assert len(revenue) == 24 and months[-1]["month"] == revenue[-1]["month"]
    assert client.get(f"{API}/customers/{scenario.alfa}/lapsed-items").json() == []     # every sale is recent here
    assert client.get(f"{API}/customers/99999/months").json() == []


def test_search(client, scenario):
    assert login(client, "anna").status_code == 200

    def search(q: str) -> list[str]:
        return [h["partner_code"] for h in client.get(f"{API}/customers", params={"q": q}).json()]
    hits = search("partner")
    assert scenario.alfa in hits and len(hits) <= 20
    assert search("PÁRTNER") == hits                      # case and accents do not matter
    assert search("%%") == [] and search("_%") == []      # no wildcards
    assert search(scenario.alfa.lstrip("0"))[0] == scenario.alfa    # a partner code, leading zeros or not
    assert client.get(f"{API}/customers", params={"q": "p"}).json() == {"error": "invalid_request", "fields": ["query.q"]}
    code = scenario.conn.execute("select item_code from lookup.item order by item_code limit 1").fetchone()[0]
    found = client.get(f"{API}/items", params={"q": code.upper().replace(" ", "-")}).json()
    assert found[0]["item_code"] == code                  # spacing, punctuation and case do not matter
    # an old code finds the item it was renamed to (renames themselves: tests/test_dbt_products.py)
    conn = scenario.conn
    conn.execute("update lookup.item set former_codes = '{ABC 1/2}', former_code_keys = '{abc12}' "
                 "where item_code = %s", (code,))
    try:
        assert [h["item_code"] for h in client.get(f"{API}/items", params={"q": "abc-1/2"}).json()] == [code]
        assert client.get(f"{API}/item", params={"code": code}).json()["former_codes"] == ["ABC 1/2"]
    finally:
        conn.execute("update lookup.item set former_codes = '{}', former_code_keys = '{}' where item_code = %s", (code,))


def test_paging(client, scenario):
    assert login(client, "anna").status_code == 200
    url = f"{API}/customers/{scenario.alfa}/invoices"
    first = client.get(url, params={"size": 2}).json()
    assert first["total"] >= 3 and len(first["items"]) == 2
    assert [i["issue_date"] for i in first["items"]] == sorted((i["issue_date"] for i in first["items"]), reverse=True)
    assert client.get(url, params={"page": 99}).json()["items"] == []
    assert client.get(url, params={"size": 101}).json()["error"] == "invalid_request"


def test_answers_carry_the_security_headers(client):
    for response in (client.get(f"{API}/health"), client.get(f"{API}/auth/me"), client.get("/nowhere")):
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert len(response.headers["x-request-id"]) == 32
    assert client.get("/nowhere").json() == {"error": "not_found"}


def test_refused_input_is_not_echoed(client):
    secret = "TITKOS" + "x" * 600
    response = client.post(f"{API}/auth/login", json={"username": "anna", "password": secret}, headers=CSRF)
    assert response.status_code == 422 and "TITKOS" not in response.text
    assert response.json() == {"error": "invalid_request", "fields": ["password"]}


def test_docs_only_in_dev_mode(scenario):
    from starlette.testclient import TestClient

    from api.main import create_app
    with TestClient(create_app(make_settings()), base_url=ORIGIN) as client:
        assert [client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404, 404, 404]
    with TestClient(create_app(make_settings(dev=True)), base_url=ORIGIN) as client:
        assert [client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [200, 200, 200]
        assert "content-security-policy" not in client.get("/docs").headers   # the page loads its own scripts


def test_freshness(client, scenario):
    assert login(client, "anna").status_code == 200
    sources = {s["source_id"]: s for s in client.get(f"{API}/freshness").json()}
    assert set(sources) == {"partner_export", "vegszamlak", "vegszamla_sorok", "vevoi_szamlak_teljesitesei"}
    limit = scenario.conn.execute("select max_age_days from core.source_freshness where source_id = 'vegszamlak'")
    assert sources["vegszamlak"]["max_age_days"] == limit.fetchone()[0]
    assert sources["vegszamlak"]["is_stale"] is True                    # October data
    covered = scenario.conn.execute("select max(range_to) from meta.source_file where source_id = 'vegszamlak'")
    assert sources["vegszamlak"]["known_until"] == covered.fetchone()[0].isoformat()   # range files: their last day
    assert sources["partner_export"]["known_until"] is None


def test_date_window(client, scenario):
    assert login(client, "anna").status_code == 200
    assert client.get(f"{API}/date-window").json() == {
        "window_months": TEST_SETTINGS["lookup_window_months"],
        "payment_window_days": TEST_SETTINGS["payment_score_window_days"]}


def test_account_tool(client, scenario):
    from tools.lookup_users import purge, reset_password, set_active
    conn = scenario.conn
    assert login(client, "dora").status_code == 200
    temporary = reset_password(conn, "dora")
    assert client.get(f"{API}/auth/me").json() == {"error": "not_logged_in"}        # logged out everywhere
    assert login(client, "dora", temporary).json()["must_change_password"] is True
    set_active(conn, "dora", False)
    assert client.get(f"{API}/auth/me").json() == {"error": "not_logged_in"}
    assert login(client, "dora", temporary).json() == {"error": "invalid_credentials"}
    set_active(conn, "dora", True)
    conn.execute("insert into app.access_log (at, action) values (now() - interval '13 months', 'login_failed')")
    logs, _ = purge(conn)
    assert logs >= 1 and conn.execute(
        "select count(*) from app.access_log where at < now() - interval '12 months'").fetchone()[0] == 0
