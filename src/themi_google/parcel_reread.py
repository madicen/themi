"""PD1: reading the last month's mail again for tracking numbers the new finder knows.

Emails sorted before PD1 kept only UPS, USPS, FedEx and Amazon numbers, so a parcel from
UniUni, Veho or Pitney Bowes (the Heavys headphones of 2026-11-28) never became a parcel.
`reread` runs the finder over the stored text of the last `DAYS` days (a link's address is
in the text, in parentheses, so link numbers are found too), saves what it finds on the
email, and sends each email with a number it didn't have before through triage once more,
for its parcels only (`EmailTriage.parcels_again`): its category, summary and any message
stay as they were.

It runs as a job (at start and twice a day), not a command, because triage needs the
running Themi's model router. Running it again finds nothing new and asks no model, so it
costs nothing once it has caught up.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.ai.errors import AIError
from themi.localtime import to_utc_iso
from themi.mail import Emails
from themi.mail.tracking import Found, as_json, find, from_json

if TYPE_CHECKING:
    from themi_google.deliveries import Deliveries
    from themi_google.triage import EmailTriage

log = logging.getLogger(__name__)

DAYS = 30
EVERY = timedelta(hours=12)


def _merged(old: list[Found], new: list[Found]) -> list[Found]:
    """What the email had, with the new finder's numbers added and links filled in."""
    by_key = {(f.carrier, f.number): f for f in old}
    numbers = {f.number for f in old}
    for f in new:
        same = by_key.get((f.carrier, f.number))
        fills_link = same is not None and not same.link and f.link
        if fills_link or (same is None and f.number not in numbers):
            by_key[(f.carrier, f.number)] = f
    return list(by_key.values())


async def reread(triage: EmailTriage, deliveries: Deliveries, days: int = DAYS) -> int:
    """Find new numbers in the last `days` of sorted mail; returns how many emails went
    back through triage for their parcels."""
    db = deliveries.db
    emails = Emails(db)
    since = to_utc_iso(clock.now() - timedelta(days=days))
    rows = db.query(
        "SELECT e.*, a.member_id FROM emails e JOIN linked_accounts a ON a.id = e.account_id "
        "JOIN account_uses u ON u.account_id = a.id AND u.use = 'mail' "
        "WHERE e.received_at >= ? AND e.triage_status = 'done' AND u.switched_on = 1 "
        "AND e.copy_of IS NULL ORDER BY e.id",
        (since,),
    )
    again: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        old = from_json(row["tracking"])
        new = find(row["body_text"] or "", (), (row["from_address"] or "").lower())
        merged = _merged(old, new)
        if as_json(merged) == as_json(old):
            continue
        emails.set_tracking(row["id"], as_json(merged))
        if {f.number for f in merged} - {f.number for f in old}:
            again.setdefault(row["member_id"], []).append(
                {**row, "tracking": as_json(merged), "_old": row["tracking"]}
            )
        else:  # a link only: the parcel learns it without asking the model
            for f in merged:
                if f.link:
                    db.execute(
                        "UPDATE parcels SET tracking_url = ? "
                        "WHERE number = ? AND tracking_url = ''",
                        (f.link, f.number),
                    )
    heard = 0
    for member_id, member_rows in again.items():
        member = triage.store.get_member(member_id)
        try:
            heard += await triage.parcels_again(member, member_rows, deliveries.on_verdict)
        except AIError as exc:
            log.info("Rereading parcels for member %s waits: %s", member_id, type(exc).__name__)
            for row in member_rows:  # undo, so the next run tries these again
                emails.set_tracking(row["id"], row["_old"])
    return heard
