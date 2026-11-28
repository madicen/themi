"""PT1: tracking numbers in shipping emails (the Themi Package Tracking Plan, Part 1).

Code finds the numbers, not the model: triage is only told which numbers an email holds
and may match them to parcels (PT2). `find` searches an email's whole text and its link
addresses, a redirect link's target once (decoded, never followed), and keeps a number only
when its pattern and check digit both hold.

    find("Tracking number: 1Z5R89390357567127", (), "orders@chewy.example")
    # [Found(carrier="ups", number="1Z5R89390357567127")]

The patterns and check digits come from Jeff Keen's `tracking_number_data` (MIT), vendored
in `tracking_data/` with its licence and the release it came from (`SOURCE.md`). Only UPS,
USPS, FedEx and Amazon Logistics are used; UPS freight waybills and Amazon's international
numbers are left out (a letter and ten digits match too much ordinary text).

Numbers with a fixed prefix (UPS `1Z`, Amazon `TBA`, USPS `92`-`95`, FedEx `96`) count on
their own. A bare run of digits (FedEx 12 and 15, USPS 20, ...) passes its check digit one
time in ten by chance, so it counts only with a word like "tracking" or a carrier's name on
its line or the lines next to it (or in the link it came from). When two carriers' patterns
fit the same digits, one with a fixed prefix wins (USPS `420` + ZIP + `92...` also passes
FedEx's 34-digit check); otherwise the sender or a carrier named nearby decides; failing
that, both are kept and the first lookup that answers settles it (PT5).

PD1 (the Themi Parcel Lookup and Doorstep Plan): any other carrier's number counts when the
email names it as a tracking number ("UniUni tracking number: UUS...") or a tracking link
holds it (`track.shipveho.com/.../VHA...`). Its carrier is the label's own word or the
link's site, as a short key ("uniuni", "shipveho"). A run that a known carrier's pattern
fits but whose check digit fails is still dropped, and so is one after "order" or
"invoice". Each number keeps the one link that held it (`Found.link`), a redirect's target
when it had one, so the lookup can read that page (PD2).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from importlib import resources
from typing import Any
from urllib.parse import parse_qsl, unquote, urlsplit

CARRIERS = ("ups", "usps", "fedex", "amazon")
LEFT_OUT = frozenset({"UPS Waybill", "Amazon International"})  # by the data's `name`
# Kinds with a fixed prefix, trusted without a nearby word (by the data's `id`).
STRONG = frozenset(
    {"ups", "amazon_logistics", "usps_impb_n", "usps_impb_c", "fedex_ground_96", "fedex_ground_gsn"}
)
CONTEXT = re.compile(r"track|\bups\b|ups\.com|usps|postal|fedex|shipment|waybill", re.IGNORECASE)
HINTS = {
    "ups": re.compile(r"\bups\b|ups\.com", re.IGNORECASE),
    "usps": re.compile(r"usps|postal service|informed delivery", re.IGNORECASE),
    "fedex": re.compile(r"fedex", re.IGNORECASE),
    "amazon": re.compile(r"amazon", re.IGNORECASE),
}
REDIRECT_KEYS = frozenset({"url", "u", "redirect", "target"})
URL = re.compile(r"https?://[^\s<>\"']+")
MAX_TEXT = 60_000  # characters of an email searched
MAX_LINE = 4_000  # characters of one line or link searched
MAX_LINKS = 300
MAX_FOUND = 12
MAX_LINK = 500  # PD1: a stored link longer than this is left out
# PD1: "tracking number", "tracking #", "tracking code", "tracking no.", "tracking:" ...
LABEL = re.compile(
    r"\btracking(?:\s*(?:numbers?|num|no\b\.?|#|code|id))?(?:\s*(?:is\b|:|#))*", re.IGNORECASE
)
LABEL_REACH = 60  # characters after a label the number may start within
TOKEN = re.compile(r"[A-Za-z0-9]+")
NOT_AFTER = frozenset({"order", "invoice", "ref", "reference", "account", "confirmation"})
NOT_CARRIER = frozenset(
    {
        "the",
        "your",
        "a",
        "an",
        "our",
        "this",
        "that",
        "with",
        "and",
        "its",
        "his",
        "her",
        "their",
        "shipment",
        "shipping",
        "package",
        "order",
        "parcel",
        "item",
        "items",
        "here",
        "is",
        "see",
        "use",
        "for",
        "of",
        "to",
        "check",
        "view",
        "add",
        "my",
        "new",
        "valid",
        "carrier",
        "other",
        "no",
        "by",
        "via",
        "on",
        "in",
        "you",
        "we",
        "own",
    }
)
LINK_SKIP = frozenset({"www", "track", "tracking", "tracker", "trackpb", "t", "m", "app", "go"})
MAIL_HOST = re.compile(
    r"^(?:click|clicks|email|emails|e|links?|trk|l|ct|em|url\d*|mail)\.|sendgrid|list-manage"
    r"|mandrillapp|mailchimp|mailgun|sparkpost|klclick|shopifyemail|pstmrk|hubspot|hs-?sites"
    r"|customeriomail|klaviyo|mcsv|exacttarget|sailthru|braze|iterable|awstrack|rs6\.net",
    re.IGNORECASE,
)
OWN_SITES = re.compile(r"(?:^|\.)(?:usps|ups|fedex|amazon)\.com$", re.IGNORECASE)
CLICKS = re.compile(r"/(?:click|open|unsubscribe)\b", re.IGNORECASE)
SLUG = re.compile(r"^[a-z0-9][a-z0-9.-]{0,29}$")


@dataclass(frozen=True)
class Found:
    carrier: str  # one of CARRIERS, or PD1's key for another carrier ("uniuni")
    number: str  # as the carrier writes it, no spaces: "1Z5R89390357567127"
    link: str = field(default="", compare=False)  # PD1: the link that held it, or ""

    def as_json(self) -> dict[str, str]:
        out = {"carrier": self.carrier, "number": self.number}
        if self.link:
            out["link"] = self.link
        return out


@dataclass(frozen=True)
class Kind:
    carrier: str
    id: str
    pattern: re.Pattern[str]
    check: Callable[[str, str], bool] | None
    prepend: tuple[re.Pattern[str], str] | None
    strong: bool


@dataclass(frozen=True)
class Candidate:
    kind: Kind
    number: str
    start: int
    end: int


def _python_regex(parts: str | list[str]) -> str:
    text = "".join(parts) if isinstance(parts, list) else parts
    return re.sub(r"\(\?<(?=[A-Za-z])", "(?P<", text)  # Ruby's named groups


def mod10(seq: str, check: str, extras: dict[str, Any]) -> bool:
    """The data set's mod 10, as its Ruby reference has it: letters count (ord - 3) % 10."""
    chars = list(reversed(seq)) if extras.get("reverse") else list(seq)
    total = 0
    for i, c in enumerate(chars):
        x = int(c) if c.isdigit() else (ord(c) - 3) % 10
        if extras.get("odds_multiplier") and i % 2 == 1:
            x *= int(extras["odds_multiplier"])
        elif extras.get("evens_multiplier") and i % 2 == 0:
            x *= int(extras["evens_multiplier"])
        total += x
    digit = total % 10
    digit = 10 - digit if digit else 0
    return check.isdigit() and digit == int(check)


def sum_product(seq: str, check: str, extras: dict[str, Any]) -> bool:
    weights = extras.get("weightings") or []
    total = sum(int(a) * b for a, b in zip(seq, weights, strict=False) if a.isdigit())
    return check.isdigit() and total % extras["modulo1"] % extras["modulo2"] == int(check)


CHECKS: dict[str, Callable[[str, str, dict[str, Any]], bool]] = {
    "mod10": mod10,
    "sum_product_with_weightings_and_modulo": sum_product,
}


def _kind(carrier: str, raw: dict[str, Any]) -> Kind | None:
    validation = raw.get("validation") or {}
    checksum = validation.get("checksum")
    check: Callable[[str, str], bool] | None = None
    if checksum:
        how = CHECKS.get(checksum["name"])
        if how is None:
            return None  # a check digit this module doesn't know: never guess
        check = lambda seq, digit, how=how, extras=checksum: how(seq, digit, extras)  # noqa: E731
    prepend = None
    if fmt := (validation.get("serial_number_format") or {}).get("prepend_if"):
        prepend = (re.compile(_python_regex(fmt["matches_regex"])), str(fmt["content"]))
    body = _python_regex(raw["regex"])
    pattern = re.compile(rf"(?<![A-Z0-9])(?:{body})(?![A-Z0-9])")
    ident = str(raw.get("id") or raw["name"])
    return Kind(carrier, ident, pattern, check, prepend, ident in STRONG)


@cache
def kinds() -> tuple[Kind, ...]:
    """Every kind of number Themi looks for, from the vendored data."""
    root = resources.files("themi_google") / "tracking_data"
    found: list[Kind] = []
    for carrier in CARRIERS:
        data = json.loads((root / f"{carrier}.json").read_text(encoding="utf-8"))
        for raw in data["tracking_numbers"]:
            if raw["name"] in LEFT_OUT:
                continue
            kind = _kind(carrier, raw)
            if kind is not None:
                found.append(kind)
    return tuple(found)


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _valid(kind: Kind, m: re.Match[str]) -> bool:
    if kind.check is None:
        return True
    groups = m.groupdict()
    serial, digit = (
        _squash(groups.get("SerialNumber") or ""),
        _squash(groups.get("CheckDigit") or ""),
    )
    if not serial or not digit:
        return False
    if kind.prepend is not None and kind.prepend[0].match(serial):
        serial = kind.prepend[1] + serial
    return kind.check(serial, digit)


def _number(m: re.Match[str]) -> str:
    """The number to track: a USPS routing prefix (420 and a ZIP code) left off."""
    groups = m.groupdict()
    if groups.get("RoutingApplicationId") and groups.get("SerialNumber") is not None:
        return _squash(m.string[m.start("SerialNumber") : m.end("CheckDigit")])
    return _squash(m.group(0))


def candidates(text: str) -> list[Candidate]:
    """Every pattern match in one line whose check digit holds, longest first."""
    upper = text[:MAX_LINE].upper()
    out = [
        Candidate(kind, _number(m), m.start(), m.end())
        for kind in kinds()
        for m in kind.pattern.finditer(upper)
        if _valid(kind, m)
    ]
    return sorted(out, key=lambda c: (-(c.end - c.start), c.start))


def _pick(found: list[Candidate], context: str, sender: str) -> list[Found]:
    """Drop a match inside a longer one, weak kinds without a nearby word, and settle a
    clash (two carriers on the same digits) by the sender or a carrier named nearby."""
    has_context = bool(CONTEXT.search(context))
    taken: list[tuple[int, int]] = []
    groups: dict[tuple[int, int], list[Candidate]] = {}
    for c in found:
        span = (c.start, c.end)
        if span not in groups and any(s <= c.start and c.end <= e for s, e in taken):
            continue
        if not c.kind.strong and not has_context:
            continue
        if span not in groups:
            taken.append(span)
            groups[span] = []
        groups[span].append(c)
    out: list[Found] = []
    for group in groups.values():
        if any(c.kind.strong for c in group):  # a fixed prefix is the surer reading
            group = [c for c in group if c.kind.strong]
        carriers = {c.kind.carrier for c in group}
        if len(carriers) > 1:
            hinted = {
                name
                for name in carriers
                if HINTS[name].search(sender) or HINTS[name].search(context)
            }
            if len(hinted) == 1:
                group = [c for c in group if c.kind.carrier in hinted]
        for c in group:
            out.append(Found(c.kind.carrier, c.number))
    return out


def _target(link: str) -> tuple[str, bool]:
    """A link as it's searched: a redirect's target, decoded once (and True), else the link
    itself. Nothing is fetched."""
    link = link[:MAX_LINE]
    try:
        query = urlsplit(link).query
    except ValueError:
        return unquote(link), False
    for key, value in parse_qsl(query, keep_blank_values=False):
        if key.lower() in REDIRECT_KEYS and value.lower().startswith(("http://", "https://")):
            return unquote(value), True
    return unquote(link), False


def _link_texts(links: Iterable[str]) -> list[str]:
    """Each link as text to search, and a redirect's target once, decoded. Nothing is
    fetched."""
    out: list[str] = []
    for link in list(links)[:MAX_LINKS]:
        link = link[:MAX_LINE]
        out.append(unquote(link))
        try:
            query = urlsplit(link).query
        except ValueError:
            continue
        for key, value in parse_qsl(query, keep_blank_values=False):
            if key.lower() in REDIRECT_KEYS and value:
                out.append(unquote(value))
    return out


def slug(name: str) -> str:
    """A carrier's key from its name: "Pitney Bowes" -> "pitney-bowes"; "" for none."""
    words = re.findall(r"[a-z0-9]+", name.casefold())
    return "-".join(words)[:30].strip("-")


def _plausible(token: str, carrier: str = "") -> bool:
    """PD1: a run that could be a tracking number: 8 to 40 letters and digits with at least
    2 digits (or 10 or more capitals with a digit: Veho's "VHA6DD..."). A known carrier's
    fixed-prefix kind with a bad check digit is wrong, not new, and so is a bare-digit
    kind's when nothing names another carrier ("FedEx tracking: 996578788855"); a Pitney
    Bowes number shaped like a USPS one still counts."""
    digits = sum(c.isdigit() for c in token)
    capitals = len(token) >= 10 and token.isupper() and digits >= 1
    if not 8 <= len(token) <= 40 or (digits < 2 and not capitals):
        return False
    upper = token.upper()
    for k in kinds():
        if k.pattern.fullmatch(upper) and (k.strong or not carrier or k.carrier == carrier):
            return False
    return True


def _label_carrier(before: str) -> str:
    """The carrier a label names in the words just before it ("UniUni tracking number")."""
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9&.'-]*", before)[-2:]
    while words and words[0].casefold() in NOT_CARRIER:
        words = words[1:]
    if not words or words[-1].casefold() in NOT_CARRIER:
        return ""
    return slug(" ".join(words))


def _after_label(text: str, carrier: str = "") -> str:
    """The first plausible number in a stretch after a label, or "": spaced digit groups
    joined, nothing that follows "order" or "invoice"."""
    text = URL.sub(" ", text[:LABEL_REACH])  # a link after the words is a link's to read
    text = re.sub(r"(?<=\d) (?=\d)", "", text)
    previous = ""
    for m in TOKEN.finditer(text):
        token = m.group(0)
        if _plausible(token, carrier) and previous.casefold() not in NOT_AFTER:
            return token.upper()
        previous = token
    return ""


def _labelled(lines: list[str]) -> list[tuple[str, str]]:
    """PD1: (carrier key or "", number) for each number an email names as a tracking number,
    on the label's line or the next one with text."""
    out: list[tuple[str, str]] = []
    for i, line in enumerate(lines):
        line = URL.sub(lambda u: " " * len(u.group(0)), line[:MAX_LINE])  # words, not links
        for m in LABEL.finditer(line):
            carrier = _label_carrier(line[: m.start()])
            number = _after_label(line[m.end() :], carrier)
            if not number and not line[m.end() :].strip():
                after = next((x for x in lines[i + 1 : i + 3] if x.strip()), "")
                number = _after_label(after.strip(), carrier)
            if number:
                out.append((carrier, number))
    return out


def _host_carrier(host: str) -> str:
    parts = [p for p in host.casefold().split(".") if p]
    while len(parts) > 2 and parts[0] in LINK_SKIP:
        parts = parts[1:]
    return slug(parts[-2] if len(parts) >= 2 else parts[0]) if parts else ""


def _in_link(link: str, redirected: bool) -> list[tuple[str, str]]:
    """PD1: numbers a tracking link holds, with the carrier its site names. A mail
    service's click link counts only through the target it redirects to."""
    try:
        parts = urlsplit(link)
    except ValueError:
        return []
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not host:
        return []
    if "track" not in (host + parts.path + parts.fragment).casefold():
        return []
    if MAIL_HOST.search(host) and not redirected:
        return []
    if OWN_SITES.search(host) or CLICKS.search(parts.path):
        return []  # the big four's numbers come from their patterns; a click is a counter
    carrier = _host_carrier(host)
    out = []
    for token in TOKEN.findall(f"{parts.path} {parts.query} {parts.fragment}"):
        has_lower = any(c.islower() for c in token)
        if _plausible(token, carrier) and (token.isdigit() or not has_lower):
            out.append((carrier, token.upper()))
    return out


def _keepable(link: str) -> str:
    link = link.strip().rstrip(".,;:)]")
    ok = link.lower().startswith(("http://", "https://")) and len(link) <= MAX_LINK
    return link if ok else ""


def find(text: str, links: Sequence[str] = (), sender: str = "") -> list[Found]:
    """The tracking numbers in an email: its text (all of it, up to MAX_TEXT), its links
    and the links written out in the text. In the order found, each once, with the link
    that held it (PD1)."""
    lines = text[:MAX_TEXT].splitlines()
    seen: dict[tuple[str, str], Found] = {}

    def keep(found: Iterable[Found]) -> None:
        for f in found:
            seen.setdefault((f.carrier, f.number), f)

    for i, line in enumerate(lines):
        if not line.strip():
            continue
        context = " ".join(lines[max(0, i - 1) : i + 2])
        keep(_pick(candidates(line), context, sender))
    written = [u.rstrip(".,;:)]") for line in lines for u in URL.findall(line)]
    every = [*links, *written][:MAX_LINKS]
    for link in _link_texts(every):
        keep(_pick(candidates(link), link, sender))
    # PD1: any carrier's number, named as one or held by a tracking link
    known = {f.number for f in seen.values()}
    targets = [_target(link) for link in every]
    others: list[tuple[str, str]] = _labelled(lines)
    for target, redirected in targets:
        others += _in_link(target, redirected)
    by_number: dict[str, str] = {}
    for carrier, number in others:
        if number not in known and (carrier or number not in by_number):
            by_number[number] = by_number.get(number) or carrier
    for number, carrier in by_number.items():
        holder = next((t for t, _ in targets if number in t.upper()), "")
        keep([Found(carrier or _host_carrier(urlsplit(holder).hostname or "") or "other", number)])
    out = []
    for f in list(seen.values())[:MAX_FOUND]:
        holder = next((t for t, _ in targets if f.number in t.upper().replace(" ", "")), "")
        out.append(replace(f, link=_keepable(holder)) if holder else f)
    return out


def as_json(found: Iterable[Found]) -> str:
    return json.dumps([f.as_json() for f in found])


def from_json(raw: str | None) -> list[Found]:
    """An email row's `tracking`, back as Founds; anything malformed is left out."""
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return []
    out: list[Found] = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        carrier, number = str(item.get("carrier") or ""), str(item.get("number") or "")
        known = carrier in CARRIERS and number
        other = SLUG.match(carrier) and re.fullmatch(r"[A-Z0-9]{8,40}", number)  # PD1
        if known or other:
            out.append(Found(carrier, number, _keepable(str(item.get("link") or ""))))
    return out
