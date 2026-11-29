"""PD1: last month's mail read again, so a parcel from a carrier PT1 didn't know becomes one.

On 2026-11-28 a Heavys order (UniUni) had shipped on the 19th, before PT1; its emails held
the number but no parcel came of them. `parcels.reread` finds the number now and sends the
email through triage once more for its parcels only.
"""

from __future__ import annotations

import json

from tests.fakes.gmail_api import FakeGmail
from tests.scenarios.harness import Scenario
from tests.scenarios.test_triage import arrive, inbox, verdict  # noqa: F401  (the fixture)

UNIUNI = "UUS6BJ0000000017209"
SHIPPED = (
    "One item in your order is on the way.\n"
    f"UniUni tracking number: {UNIUNI}\n"
    f"( https://track.flexport.com/{UNIUNI} )\n"
)


async def test_an_old_shipping_email_becomes_a_parcel_without_a_second_message(
    scenario: Scenario,
    inbox: FakeGmail,  # noqa: F811
) -> None:
    (shipped,) = await arrive(
        scenario,
        inbox,
        {"sender": "Heavys <support@heavys.example>", "subject": "On its way", "text": SHIPPED},
    )
    db = scenario.app.db
    db.execute("UPDATE emails SET tracking = '[]' WHERE id = ?", (shipped,))  # as before PD1
    scenario.primary.queue_structured({"results": [verdict(shipped, "confirmation")]})
    assert await scenario.run_periodic("email.triage") == 1
    assert db.query("SELECT * FROM parcels") == []
    actions_before = db.scalar("SELECT COUNT(*) FROM pending_actions")
    sent_before = db.scalar("SELECT COUNT(*) FROM outbox")

    scenario.primary.queue_structured(
        {
            "results": [
                {
                    **verdict(shipped, "routine"),  # the category isn't taken this time
                    "parcels": [
                        {
                            "shop": "Heavys",
                            "tracking": UNIUNI,
                            "date": "",
                            "status": "on_the_way",
                            "problem": "",
                            "window": "",
                        }
                    ],
                }
            ]
        }
    )
    assert await scenario.run_periodic("parcels.reread") == 1

    [parcel] = db.query("SELECT * FROM parcels")
    assert (parcel["shop"], parcel["number"], parcel["carrier"]) == ("Heavys", UNIUNI, "uniuni")
    assert parcel["tracking_url"] == f"https://track.flexport.com/{UNIUNI}"
    email = db.one("SELECT category, tracking FROM emails WHERE id = ?", (shipped,))
    assert email is not None
    assert email["category"] == "confirmation"
    assert [f["number"] for f in json.loads(email["tracking"])] == [UNIUNI]
    assert db.scalar("SELECT COUNT(*) FROM pending_actions") == actions_before
    assert db.scalar("SELECT COUNT(*) FROM outbox") == sent_before

    # caught up: a second run finds nothing new and asks no model
    calls = len(scenario.primary.requests)
    assert await scenario.run_periodic("parcels.reread") == 0
    assert len(scenario.primary.requests) == calls
