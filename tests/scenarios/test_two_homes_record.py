"""HH16 (Themi Two Homes Plan, "Keeping two copies"): Ivo's medicines, doses and allergies, kept
in Gale's home and in Hana's."""

from __future__ import annotations

from datetime import time, timedelta

import pytest

from tests.fixtures.households import apart, links_of
from tests.fixtures.two_homes import (
    MED,
    Apart,
    doses,
    give,
    homes,
    linked,
    me,
    meds,
    meet,
    now_in,
    record,
    save,
    shown,
)
from themi import clock
from themi_home import keys
from themi_home.baby import BabySettings
from themi_home.two_homes_wire import HomesError

__all__ = ["apart", "homes"]


async def test_a_change_is_sent_as_its_made(homes: Apart) -> None:
    gale, hana, _ = homes
    save(gale)
    assert gale.app.scheduler is not None
    await gale.app.scheduler.run_due()
    assert now_in(hana).dose == "5ml"  # type: ignore[union-attr]
    await hana.app.outbox.flush()
    assert hana.inbox("Hana")[-1] == (
        "From Ivo's other home:\n- Amoxicillin, 5ml, at least 8 hours apart"
    )


async def test_doses_are_never_overwritten_and_say_only_the_other_home(homes: Apart) -> None:
    gale, hana, between = homes
    give(gale)
    clock.advance(timedelta(minutes=1))
    give(hana)
    await meet(gale, hana)
    assert [d.by_name for d in doses(gale)] == ["Gale", "the other home"]
    assert [d.by_name for d in doses(hana)] == ["the other home", "Hana"]
    assert "Gale" not in str(between.sent[-6:])
    # a parent may turn names on, for their own home's
    links_of(gale).share(me(gale), linked(gale).id, {"names"}, False)
    clock.advance(timedelta(hours=9))
    give(gale)
    await meet(gale)
    assert doses(hana)[-1].by_name == "Gale, at the other home"
    assert len(doses(gale)) == len(doses(hana)) == 3


@pytest.mark.parametrize("last", [0, 1])
async def test_the_newest_medicine_shows_with_the_earlier_until_both_have_seen_it(
    homes: Apart, last: int
) -> None:
    gale, hana, between = homes
    save(gale)
    await meet(gale)
    between.down = True  # both change it, apart
    first, second = (hana, gale) if last == 0 else (gale, hana)
    save(first, dose="4ml")
    clock.advance(timedelta(minutes=5))
    save(second, dose="6ml")
    between.down = False
    await meet(gale, hana)
    for home in (gale, hana):
        assert now_in(home).dose == "6ml"  # type: ignore[union-attr]
        assert "4ml" in shown(home).earlier
    record(gale).see(me(gale), linked(gale), shown(gale).id)
    await meet(gale)
    assert shown(gale).earlier and shown(hana).earlier  # until a guardian in each has
    record(hana).see(me(hana), linked(hana), shown(hana).id)
    await meet(hana)
    assert not shown(gale).earlier and not shown(hana).earlier


async def test_a_stop_reaches_the_other_home(homes: Apart) -> None:
    gale, hana, _ = homes
    save(gale)
    await meet(gale)
    meds(hana).stop(me(hana), hana.child("Ivo").id, MED)
    await meet(hana)
    assert now_in(gale) is None
    await gale.app.outbox.flush()
    assert "Amoxicillin is stopped" in gale.inbox("Gale")[-1]


@pytest.mark.parametrize("who", [0, 1])
async def test_while_the_intervals_differ_both_are_kept_until_each_home_agrees(
    homes: Apart, who: int
) -> None:
    gale, hana, between = homes
    between.down = True
    save(gale, "Tylenol", "2.5ml", 4)
    save(hana, "Tylenol", "2.5ml", 6)
    between.down = False
    await meet(gale, hana)
    ivo = gale.child("Ivo").id
    assert record(gale).intervals(ivo, "Tylenol") == (4, 6)
    assert record(hana).intervals(hana.child("Ivo").id, "infant Tylenol") == (6, 4)
    agrees, other = (gale, hana) if who == 0 else (hana, gale)
    page = await agrees.page(me(agrees).name, f"/children/home?child={agrees.child('Ivo').id}")
    assert "The homes differ" in page and "every 4 hours" in page and "every 6 hours" in page
    with pytest.raises(HomesError, match="one of the two"):
        record(agrees).agree(me(agrees), linked(agrees), shown(agrees).id, 1)
    theirs = 6 if who == 0 else 4
    assert record(agrees).agree(me(agrees), linked(agrees), shown(agrees).id, theirs)
    await meet(agrees)
    for home in (agrees, other):
        assert record(home).intervals(home.child("Ivo").id, "Tylenol") is None
        assert now_in(home, "Tylenol").every_hours == theirs  # type: ignore[union-attr]


async def test_one_home_changing_an_agreed_interval_reopens_it(homes: Apart) -> None:
    gale, hana, _ = homes
    save(gale)
    await meet(gale)
    save(hana, every=6)
    await meet(hana)
    assert record(gale).intervals(gale.child("Ivo").id, MED) == (8, 6)
    assert record(hana).intervals(hana.child("Ivo").id, MED) == (6, 8)


async def test_an_allergy_counts_at_once_and_goes_only_when_each_home_says(homes: Apart) -> None:
    gale, hana, _ = homes
    record(gale).add_allergy(me(gale), linked(gale), "Peanuts")
    await meet(gale)
    ivo = hana.child("Ivo").id
    assert record(hana).allergy_words(ivo) == ["Peanuts"]
    card = hana.app.services.get(keys.sitter_links)
    assert card.allergies(hana.child("Ivo")) == "Peanuts"
    (theirs,) = record(hana).allergies(ivo)
    assert not record(hana).take_away(me(hana), linked(hana), theirs.id)
    await meet(hana)
    for home in (gale, hana):
        assert record(home).allergy_words(home.child("Ivo").id) == ["Peanuts"]
    await gale.app.outbox.flush()
    assert "It stays until you say so too" in gale.inbox("Gale")[-1]
    # kept there: it counts again in both; then both take it away
    (ours,) = record(gale).allergies(gale.child("Ivo").id)
    record(gale).keep_allergy(me(gale), linked(gale), ours.id)
    await meet(gale)
    assert not record(hana).allergies(ivo)[0].gone_here
    record(hana).take_away(me(hana), linked(hana), theirs.id)
    await meet(hana)
    assert record(gale).take_away(me(gale), linked(gale), ours.id)
    await meet(gale)
    for home in (gale, hana):
        assert record(home).allergies(home.child("Ivo").id) == []


async def test_the_allergies_setting_crosses_while_its_about_one_child(homes: Apart) -> None:
    gale, hana, _ = homes
    ivo = hana.child("Ivo").id
    gale.store.set_household_value(BabySettings.module, "allergies", "None known")
    await gale.run_periodic("two_homes.sync")
    assert record(hana).allergy_words(ivo) == []
    gale.store.set_household_value(BabySettings.module, "allergies", "eggs, bee stings")
    await gale.run_periodic("two_homes.sync")
    assert record(hana).allergy_words(ivo) == ["eggs", "bee stings"]
    gale.store.set_household_value(BabySettings.module, "allergies", "eggs")
    await gale.run_periodic("two_homes.sync")
    assert [a.gone_there for a in record(hana).allergies(ivo)] == [False, True]
    # with a second child in the home nobody can say whose it is
    gale.store.create_child(me(gale), "Bo", gale.child("Ivo").birth_date)
    gale.store.set_household_value(BabySettings.module, "allergies", "eggs, milk")
    await gale.run_periodic("two_homes.sync")
    assert "milk" not in record(hana).allergy_words(ivo)


async def test_a_week_apart_then_together_again(homes: Apart) -> None:
    gale, hana, between = homes
    between.down = True
    save(gale)
    for _ in range(7):
        give(gale)
        clock.advance(timedelta(hours=12))
        give(hana, "Tylenol")
        clock.advance(timedelta(hours=12))
        await gale.run_periodic("two_homes.sync")
        await hana.run_periodic("two_homes.sync")
    assert len(doses(gale)) == len(doses(hana)) == 7
    between.down = False
    await hana.run_periodic("two_homes.sync")
    await hana.run_periodic("two_homes.sync")
    assert [d.at for d in doses(gale)] == [d.at for d in doses(hana)]
    assert len(doses(gale)) == 14
    assert now_in(hana) is not None


async def test_a_missing_change_is_asked_for_and_a_repeated_one_counts_once(homes: Apart) -> None:
    gale, hana, _ = homes
    for _ in range(3):
        give(gale)
    link_, changes = linked(hana), record(gale)._after(linked(gale), 0)
    before = record(hana)._have(link_)["have"]
    fresh = [c for c in changes if c["seq"] > before]
    await record(hana)._take_in(link_, fresh[1:])
    assert record(hana)._have(link_)["have"] == before and doses(hana) == []
    await record(hana)._take_in(link_, fresh + fresh)
    assert len(doses(hana)) == 3


async def test_a_home_put_back_from_an_older_copy_loses_no_dose(homes: Apart) -> None:
    gale, hana, _ = homes
    db, was = gale.app.db, linked(gale)
    give(gale)
    give(gale)
    await meet(gale)
    heard = record(gale)._counts(was)[0]
    # the copy is from before those two; then three more are given
    db.execute("DELETE FROM two_homes_changes WHERE seq > ?", (heard - 2,))
    db.execute("UPDATE two_homes_links SET ours_heard = ?", (heard - 2,))
    for _ in range(3):
        give(gale)
    await meet(gale)
    assert len(doses(hana)) == 5


async def test_what_was_shared_stays_when_the_link_ends_and_no_more_crosses(homes: Apart) -> None:
    gale, hana, between = homes
    save(gale)
    give(gale)
    record(gale).add_allergy(me(gale), linked(gale), "Peanuts")
    await meet(gale)
    await links_of(hana).end(me(hana), linked(hana).id)
    ivo = hana.child("Ivo").id
    assert now_in(hana) is not None and len(doses(hana)) == 1
    assert record(hana).allergy_words(ivo) == ["Peanuts"]
    sent = len(between.sent)
    give(gale)
    await gale.run_periodic("two_homes.sync")
    assert len(between.sent) == sent and len(doses(hana)) == 1
    # now a guardian here is enough
    assert record(hana).take_away(me(hana), linked(hana), record(hana).allergies(ivo)[0].id)
    assert record(hana).allergy_words(ivo) == []


def test_a_medicines_times_cross(homes: Apart) -> None:
    gale = homes[0]
    ivo = gale.child("Ivo").id
    meds(gale).save(me(gale), ivo, MED, "5ml", times=(time(20), time(8)), days=10)
    sent = record(gale)._after(linked(gale), 0)[-1]["body"]
    assert sent["times"] == ["08:00", "20:00"] and sent["ends"]
