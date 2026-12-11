"""Deterministic, recognisably synthetic replacement values.

Every replacement is derived from HMAC-SHA256 with the secret key, so
the same real value always gets the same pseudonym (in every file and
every source) and nobody without the key can reverse it by trying
candidates. Every pseudonym is also recognisably synthetic (example.com,
"Partner 01111 Kft.", invented surnames and streets, a 000 phone block),
so it cannot be mistaken for — or collide with — real data.

Numbers are hidden by secret factors, each the same in every file:
  partner factor   every amount of a partner's documents (below 1)
  list factor      an item's list and sale prices (1 or more), so a list price stays above every
                   price actually charged for the item
  cost factor      an item's purchase prices (below every partner factor), so a cost stays below
                   every price charged
  quantity factor  every quantity of an item × 1, 2, 4 or 5, and its unit prices and unit weight
                   divided by the same, so every amount and total weight stays what it was
"""
from __future__ import annotations

import hashlib
import hmac
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal

# ── Config ──────────────────────────────────────────────────────────────
EMAIL_DOMAIN = "example.com"
PERCENT_MASK = "X"                   # replaces a number written before a % sign
EMAIL_MASK = "[email]"               # replaces an email address in free text
NUMBER_MASK = "[szám]"               # replaces a long number in free text (phone, tax number, bank account)
NUMBER_MASK_DIGITS = 8               # numbers with at least this many digits count as long
TEXT_PLACEHOLDER = "Kedvezmény: X%"  # replaces a whole free-text value (rule placeholder)
PARTNER_PREFIX = "Partner"
LABEL_HEX = 6                        # hex digits of a label's hash (rule label)
MIN_DECIMALS = 2                     # an amount with a decimal point keeps at least this many
FACTOR_DECIMALS = 3                  # a partner's factor has this many decimals, so amount_exact needs no rounding
QUANTITY_FACTORS = (1, 2, 4, 5)      # an item's quantity factor: 1 / q is a short decimal, so prices stay exact
FEISTEL_ROUNDS = 10                  # rounds of the keyed digit permutation (partner codes, document numbers)
ITEM_CODE_PREFIX = "Cikk"            # pseudonymised item code: "Cikk <hash>"
ITEM_NAME_PREFIX = "Termék"          # its name: "Termék <the same hash>"
ITEM_HEX = 10                        # hex digits of an item's hash: no two of ~16 000 items share one
SUPPLIER_PREFIX = "Szállító"         # a supplier: "Szállító <hash>", the same in every source
SUPPLIER_HEX = 8
SUPPLIER_ITEM_PREFIX = "Szállítói cikk"   # a supplier's part number (public: it names the real product)
CATEGORY_PREFIX = "Cikkcsoport"      # an item group's name: "Cikkcsoport <hash>"
CATEGORY_HEX = 8
MSG_NO_RANGE = "The {kind} factor range is not set (ANON_{env}_FACTOR_MIN and _MAX in .env)."
# A document number: type, year, sequence (VSz-2026/00101). The type starts with a letter and may hold
# digits (the delivery note of an EU invoice: VSl2-2026/00012).
DOCUMENT_NUMBER_RE = re.compile(r"(?<![0-9A-Za-z])([A-Za-z][A-Za-z0-9]*)-([0-9]{4})/([0-9]+)(?![0-9])")
ADDRESS_PREFIX = "Cím"
PHONE_BLOCK = "000"
VAT_CORE_PREFIX = "0"               # fake tax number cores start with 0
VAT_WEIGHTS = (9, 7, 3, 1, 9, 7, 3)  # Hungarian törzsszám check digit weights

# Invented surnames (pneumatics-flavoured), so a fake person never equals a real one.
SURNAMES = [
    "Mintás", "Próbás", "Tesztes", "Példás", "Adatos", "Szelepes", "Hengeres",
    "Tömlős", "Nyomásos", "Fittinges", "Dugattyús", "Szűrős", "Csatlakozós",
    "Légszelep", "Rugós", "Menetes", "Tömítéses", "Kompresszoros", "Gyorscsatlós",
    "Elosztós", "Hangtompós", "Olajzós", "Manométeres", "Csöves",
]
FIRST_NAMES = [
    "Anna", "Eszter", "Katalin", "Judit", "Zsófia", "Réka", "Nóra", "Ágnes",
    "Erika", "Krisztina", "Viktória", "Dóra", "Petra", "Ildikó", "Mónika",
    "Gábor", "László", "Péter", "Zoltán", "Attila", "Tamás", "István",
    "Balázs", "Dávid", "Norbert", "Ádám", "Gergely", "Krisztián", "Márk", "Bence",
]
STREET_NAMES = [
    "Szelep", "Henger", "Tömlő", "Nyomás", "Levegő", "Dugattyú", "Fitting",
    "Kompresszor", "Szűrő", "Rugó", "Menet", "Tömítés", "Minta", "Próba",
]
STREET_TYPES = ["utca", "út", "köz", "tér", "sor"]
MAX_HOUSE_NUMBER = 120

# Legal forms recognised at the end of a company name, longest first.
# The canonical spelling is what appears in the pseudonym.
LEGAL_FORMS = [
    ("Nonprofit Kft.", r"nonprofit\s+kft\.?"),
    ("Nonprofit Zrt.", r"nonprofit\s+zrt\.?"),
    ("e.v.", r"egy[eé]ni\s+v[aá]llalkoz[oó]"),
    ("GmbH & Co. KG", r"gmbh\s*&\s*co\.?\s*kg"),
    ("Sp. z o.o.", r"sp\.?\s*z\s*o\.?\s*o\.?"),
    ("spol. s r.o.", r"spol\.?\s*s\s*r\.?\s*o\.?"),
    ("Kft.", r"kft\.?"),
    ("Zrt.", r"zrt\.?"),
    ("Nyrt.", r"nyrt\.?"),
    ("Bt.", r"bt\.?"),
    ("Kkt.", r"kkt\.?"),
    ("Kht.", r"kht\.?"),
    ("Rt.", r"rt\.?"),
    ("e.v.", r"e\.?\s*v\.?|ev\."),
    ("Szövetkezet", r"sz[oö]vetkezet"),
    ("Egyesület", r"egyes[uü]let"),
    ("Alapítvány", r"alap[ií]tv[aá]ny"),
    ("GmbH", r"gmbh"),
    ("AG", r"ag"),
    ("KG", r"kg"),
    ("s.r.o.", r"s\.?\s*r\.?\s*o\.?"),
    ("d.o.o.", r"d\.?\s*o\.?\s*o\.?"),
    ("S.A.", r"s\.?\s*a\.?"),
    ("S.R.L.", r"s\.?\s*r\.?\s*l\.?"),
    ("S.p.A.", r"s\.?\s*p\.?\s*a\.?"),
    ("Ltd.", r"ltd\.?"),
    ("B.V.", r"b\.?\s*v\.?"),
]
# ────────────────────────────────────────────────────────────────────────

EMAIL_RE = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
NUMBER_RE = re.compile(r"\+?\d(?:[ /()\-]{0,2}\d)*")   # digits with at most two separators between them

_LEGAL_RES = [(canon, re.compile(rf"(?:^|[\s,])(?:{pat})\s*$", re.IGNORECASE)) for canon, pat in LEGAL_FORMS]


def normalise(value: str) -> str:
    """Case-folded, whitespace-collapsed form used as HMAC input and for comparisons."""
    return " ".join(value.split()).casefold()


def ascii_slug(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", ".", folded.lower()).strip(".")


def legal_form(name: str) -> str | None:
    for canon, rx in _LEGAL_RES:
        if rx.search(name.strip()):
            return canon
    return None


def _decimals(number_text: str) -> int:
    """Decimal places an amount keeps: as written, but at least 2 once it has any — a spreadsheet
    number loses trailing zeros (215.70 reads as 215.7), and the cents must stay."""
    return max(len(number_text.split(".")[1]), MIN_DECIMALS) if "." in number_text else 0


def plain(value: Decimal) -> str:
    """A decimal as plain text, without an exponent or trailing zeros after the point."""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def vat_check_digit(seven: str) -> int:
    return (10 - sum(w * int(d) for w, d in zip(VAT_WEIGHTS, seven)) % 10) % 10


class Pseudonymiser:
    def __init__(self, key: bytes, factor_min: Decimal, factor_max: Decimal,
                 list_range: tuple[Decimal, Decimal] | None = None,
                 cost_range: tuple[Decimal, Decimal] | None = None):
        self._key = key
        self._fmin = factor_min
        self._fmax = factor_max
        self._list = list_range
        self._cost = cost_range

    # ── primitives ──
    def _digest(self, kind: str, value: str, salt: int = 0) -> bytes:
        msg = f"{kind}\x1f{salt}\x1f{value}".encode("utf-8")
        return hmac.new(self._key, msg, hashlib.sha256).digest()

    def _int(self, kind: str, value: str, salt: int = 0) -> int:
        return int.from_bytes(self._digest(kind, value, salt)[:8], "big")

    def _digits(self, kind: str, value: str, n: int, salt: int = 0) -> str:
        out, i = "", 0
        while len(out) < n:
            out += str(int.from_bytes(self._digest(f"{kind}#{i}", value, salt), "big"))
            i += 1
        return out[-n:]

    def key_fingerprint(self) -> str:
        """Identifies the key in reports without revealing it."""
        return hashlib.sha256(b"fingerprint" + self._key).hexdigest()[:12]

    # ── rules ──
    def company_name(self, real: str, partner_id: str) -> str:
        form = legal_form(real)
        return f"{PARTNER_PREFIX} {partner_id} {form}" if form else f"{PARTNER_PREFIX} {partner_id}"

    def partner_email(self, partner_id: str) -> str:
        return f"partner{ascii_slug(partner_id)}@{EMAIL_DOMAIN}"

    def secondary_email(self, real: str, partner_id: str, same_as_real: str | None) -> str:
        if same_as_real is not None and normalise(real) == normalise(same_as_real):
            return self.partner_email(partner_id)
        tag = format(self._int("email2", normalise(real)) % 0x10000, "04x")
        return f"partner{ascii_slug(partner_id)}.{tag}@{EMAIL_DOMAIN}"

    def address_name(self, real: str, same_as_real: str | None, same_as_pseudonym: str | None,
                     address_id: str | None) -> str:
        if same_as_real is not None and normalise(real) == normalise(same_as_real) and same_as_pseudonym:
            return same_as_pseudonym
        if address_id:
            return f"{ADDRESS_PREFIX} {address_id}"
        return f"{ADDRESS_PREFIX} {self._int('addrname', normalise(real)) % 100000:05d}"

    def vat_number(self, real: str, salt: int = 0) -> str:
        compact = re.sub(r"[\s\-]", "", real).upper()
        m = re.fullmatch(r"(\d{8})(\d)(\d{2})", compact)            # 12345678-2-41
        if m:
            return f"{self._vat_core(m[1], salt)}-{m[2]}-{m[3]}"
        m = re.fullmatch(r"HU(\d{8})", compact)                        # HU12345678
        if m:
            return f"HU{self._vat_core(m[1], salt)}"
        return self._shape_preserving("vat", real, salt)               # foreign or unusual

    def _vat_core(self, real_core: str, salt: int) -> str:
        seven = VAT_CORE_PREFIX + self._digits("vatcore", real_core, 7 - len(VAT_CORE_PREFIX), salt)
        return seven + str(vat_check_digit(seven))

    def _shape_preserving(self, kind: str, real: str, salt: int) -> str:
        """Replace every digit; keep letters (country prefix, format letters such as ATU) and separators."""
        h = self._digest(kind, normalise(real), salt)
        out = []
        for i, ch in enumerate(real):
            out.append(str((h[i % len(h)] ^ (i // len(h))) % 10) if ch.isdigit() else ch)
        return "".join(out).upper()

    def street(self, real: str, salt: int = 0) -> str:
        n = self._int("street", normalise(real), salt)
        name = STREET_NAMES[n % len(STREET_NAMES)]
        kind = STREET_TYPES[(n // 97) % len(STREET_TYPES)]
        number = 1 + (n // 9973) % MAX_HOUSE_NUMBER
        return f"{name} {kind} {number}."

    def _person(self, kind: str, real: str, salt: int) -> tuple[str, str]:
        n = self._int(kind, normalise(real), salt)
        return SURNAMES[n % len(SURNAMES)], FIRST_NAMES[(n // 101) % len(FIRST_NAMES)]

    def person_name(self, real: str, salt: int = 0) -> str:
        surname, first = self._person("person", real, salt)
        return f"{surname} {first}"

    def person_email(self, real: str, salt: int = 0, fake_name: str | None = None) -> str:
        """Local part from the contact's pseudonymised name when given, else invented from the email."""
        if fake_name:
            surname, _, first = fake_name.partition(" ")
        else:
            surname, first = self._person("personemail", real, salt)
        number = self._int("personemail#n", normalise(real), salt) % 100
        return f"{ascii_slug(surname)}.{ascii_slug(first)}.{number:02d}@{EMAIL_DOMAIN}"

    def phone(self, real: str, salt: int = 0) -> str:
        """Keep the format and the first digit group; the rest becomes 000 + hashed digits."""
        pieces = re.split(r"(\d+)", real)        # text, digits, text, digits, ..., text
        runs = list(range(1, len(pieces), 2))
        if not runs:
            return PHONE_BLOCK
        if len(runs) == 1:                       # no separators: two digits act as the prefix
            run = pieces[1]
            pieces = [pieces[0], run[:2], "", run[2:], pieces[2]]
            runs = [1, 3]
        rest_len = sum(len(pieces[i]) for i in runs[1:])
        filler = (PHONE_BLOCK + self._digits("phone", normalise(real), rest_len, salt))[:rest_len]
        pos = 0
        for i in runs[1:]:
            n = len(pieces[i])
            pieces[i] = filler[pos:pos + n]
            pos += n
        return "".join(pieces)

    def placeholder(self, real: str) -> str:
        """Free text replaced as a whole: only whether the field was filled survives."""
        return TEXT_PLACEHOLDER
    
    def mask_text(self, real: str) -> str:
        """Free text: hide discounts (numbers before %), email addresses and long numbers; keep the rest."""
        text = re.sub(r"\d+(?:[.,]\d+)?(?=\s*%)", PERCENT_MASK, real)
        text = EMAIL_RE.sub(EMAIL_MASK, text)
        return NUMBER_RE.sub(lambda m: NUMBER_MASK if sum(c.isdigit() for c in m.group()) >= NUMBER_MASK_DIGITS
                             else m.group(), text)
    
    def _factor(self, kind: str, per: str, lo: Decimal, hi: Decimal) -> Decimal:
        u = Decimal(self._int(kind, per)) / Decimal(2 ** 64)
        quantum = Decimal(1).scaleb(-FACTOR_DECIMALS)
        return (lo + (hi - lo) * u).quantize(quantum, rounding=ROUND_HALF_UP)

    def factor(self, per: str) -> Decimal:
        """The secret factor of `per` (e.g. a partner code): the same in every file, FACTOR_DECIMALS
        decimals, between the configured minimum and maximum."""
        return self._factor("factor", per, self._fmin, self._fmax)

    def list_factor(self, item: str) -> Decimal:
        """An item's list-price factor (1 or more), FACTOR_DECIMALS decimals."""
        if self._list is None:
            raise ValueError(MSG_NO_RANGE.format(kind="list", env="LIST"))
        return self._factor("listfactor", item.strip(), *self._list)

    def cost_factor(self, item: str) -> Decimal:
        """An item's purchase-price factor (below every partner factor), FACTOR_DECIMALS decimals."""
        if self._cost is None:
            raise ValueError(MSG_NO_RANGE.format(kind="cost", env="COST"))
        return self._factor("costfactor", item.strip(), *self._cost)

    def quantity_factor(self, item: str) -> int:
        """An item's quantity factor, one of QUANTITY_FACTORS: the same in every file and source."""
        return QUANTITY_FACTORS[self._int("quantityfactor", item.strip()) % len(QUANTITY_FACTORS)]

    def amount(self, real: str, per: str) -> str:
        text = real.strip().replace(" ", "").replace(",", ".")
        quantum = Decimal(1).scaleb(-_decimals(text))
        return str((Decimal(text) * self.factor(per)).quantize(quantum, rounding=ROUND_HALF_UP))

    def amount_exact(self, real: str, per: str, divisor: int = 1) -> str:
        """value × factor (÷ the item's quantity factor for a unit price), not rounded: every sum and
        product of real amounts (a line is quantity × price, an advance cancels the items) holds for
        the factored ones too."""
        return self.scaled(real, self.factor(per) / divisor)

    @staticmethod
    def scaled(real: str, multiplier: Decimal) -> str:
        """value × multiplier, exact (the multipliers here are short decimals, so nothing rounds)."""
        text = real.strip().replace(" ", "").replace(",", ".")
        return plain(Decimal(text) * multiplier)

    # ── identifiers printed on documents ──
    def _permute(self, digits: str, tweak: str) -> str:
        """A keyed permutation of all digit strings of this length (a Feistel network, the idea
        behind format-preserving encryption): the same length and leading zeros, and two different
        inputs never give the same output, so codes stay unique keys."""
        n = len(digits)
        if n == 0:
            return digits
        if n == 1:
            order = sorted(range(10), key=lambda d: self._digest(f"perm1|{tweak}", str(d)))
            return str(order[int(digits)])
        u, v = n // 2, n - n // 2
        a, b = int(digits[:u]), int(digits[u:])
        width_a, width_b = u, v
        for i in range(FEISTEL_ROUNDS):
            m = u if i % 2 == 0 else v
            f = self._int(f"feistel|{tweak}|{n}|{i}", f"{b:0{width_b}d}")
            a, b = b, (a + f) % 10 ** m
            width_a, width_b = width_b, m
        return f"{a:0{width_a}d}{b:0{width_b}d}"

    def partner_code(self, real: str) -> str:
        """Another code of the same shape (01001 → 52830): the last run of digits is permuted, the
        rest kept. The same in every file and source, and never shared by two partners."""
        code = real.strip()
        runs = list(re.finditer(r"[0-9]+", code))
        if not runs:
            return f"P-{self._int('partnercode', code) % 16 ** ITEM_HEX:0{ITEM_HEX}x}"
        last = runs[-1]
        head = code[:last.start()]
        return head + self._permute(last.group(), f"partner|{head}") + code[last.end():]

    def internal_id(self, real: str, space: str) -> str:
        """An ERP database id (e.g. an item's primary_id) becomes another of the same length: a
        permutation within its `space`, so ids stay unique and stay numbers. An id without a leading
        zero never gets one, so 3712 never becomes 0457, which as a number would equal the pseudonym
        of 457 ("cycle walking": permute again until the leading zero matches, still a permutation)."""
        code = real.strip()
        if not code.isdigit():
            return f"{space}-{self._int(f'id|{space}', code) % 16 ** ITEM_HEX:0{ITEM_HEX}x}"
        fake = self._permute(code, f"id|{space}")
        while fake.startswith("0") != code.startswith("0"):
            fake = self._permute(fake, f"id|{space}")
        return fake

    def document_number(self, real: str, whole: bool = False) -> str | None:
        """Every document number in the value (VSz-2026/00101: type, year, sequence) gets another
        sequence number of the same length; type and year are kept, so does the rest of the text.
        whole=True: the value must be one document number, else None."""
        if whole and not DOCUMENT_NUMBER_RE.fullmatch(real.strip()):
            return None
        def swap(m: re.Match) -> str:
            return f"{m[1]}-{m[2]}/{self._permute(m[3], f'document|{m[1]}-{m[2]}')}"
        return DOCUMENT_NUMBER_RE.sub(swap, real.strip() if whole else real)

    def _item_hash(self, code: str) -> str:
        return f"{self._int('item', code.strip()) % 16 ** ITEM_HEX:0{ITEM_HEX}x}"

    def item_code(self, real: str) -> str:
        """An item code becomes "Cikk <hash>": the same item, the same pseudonym in every file, and no
        public list price can be looked up for it."""
        return f"{ITEM_CODE_PREFIX} {self._item_hash(real)}"

    def item_name(self, code_real: str) -> str:
        """The item's name becomes "Termék <hash>", the hash of its item code."""
        return f"{ITEM_NAME_PREFIX} {self._item_hash(code_real)}"

    def supplier(self, real: str) -> str:
        """A supplier's name becomes "Szállító <hash>": the same supplier, the same pseudonym in every
        source (the item's default supplier and its supplier list agree)."""
        return f"{SUPPLIER_PREFIX} {self._int('supplier', normalise(real)) % 16 ** SUPPLIER_HEX:0{SUPPLIER_HEX}x}"

    def supplier_item(self, real: str) -> str:
        """A supplier's part number becomes "Szállítói cikk <hash>": the manufacturer's code would
        name the real product (and its public price)."""
        return f"{SUPPLIER_ITEM_PREFIX} {self._int('supplieritem', real.strip()) % 16 ** ITEM_HEX:0{ITEM_HEX}x}"

    def category_name(self, real: str) -> str:
        """An item group's name becomes "Cikkcsoport <hash>": the same name, the same pseudonym, so a
        path of names (Útvonal) still matches the groups it names."""
        return f"{CATEGORY_PREFIX} {self._int('category', normalise(real)) % 16 ** CATEGORY_HEX:0{CATEGORY_HEX}x}"

    def label(self, real: str, path: str) -> str:
        """A stand-in for a value whose content does not matter: the field name and a short hash,
        the same for the same real value ("Ügynök 3fa2c1")."""
        name = path.rsplit("/", 1)[-1]
        return f"{name} {self._int('label', normalise(real)) % 16 ** LABEL_HEX:0{LABEL_HEX}x}"
