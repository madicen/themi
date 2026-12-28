"""The Tween stage (Children: Tween Plan, KT prompts): nine to thirteen. Allie is ten on
Tuesday 21 March 2028, 2 pm in Los Angeles."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from html import unescape
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily, adults
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, with_wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_school import her_column, say_at_the_wall, tap
from themi import clock
from themi.accounts import Child
from themi_home import keys
from themi_home.school import SchoolJobs
from themi_home.school_today import her_today
from themi_home.wall_view import WallView

PACIFIC = ZoneInfo("America/Los_Angeles")


@pytest.fixture
async def wall(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    scenario = with_wall(family, fake_telegram)
    await scenario.start()
    clock.freeze(datetime(2028, 3, 21, 14, 0, tzinfo=PACIFIC))
    try:
        yield scenario
    finally:
        await scenario.stop()


def allie_tween(s: Scenario, *grants: str) -> Child:
    erin, husband = s.member("Erin"), s.member("Husband")
    allie = s.app.store.create_child(
        erin,
        "Alex",
        date(2017, 8, 14),
        nickname="Allie",
        pronouns="she",
        guardians=adults(s.app.store),
    )
    s.app.store.add_guardian(erin, allie.id, husband.id)
    children = s.app.services.get(keys.children)
    children.turn_on(erin, allie.id, "tween")
    for grant in ("wall_column", "own_reminders", *grants):
        children.give(erin, allie.id, grant)
    return s.app.store.get_child(allie.id)


def jobs(s: Scenario) -> SchoolJobs:
    return s.app.services.get(keys.school_jobs)


def reminders_on_the_wall(s: Scenario) -> list[str]:
    column = her_column(s)
    shown = [i.title for c in [column] if c for sec in c.sections for i in sec.items]
    alerts = [a.numerals for a in WallView(s.app.services).alerts() if a.kind == "reminder"]
    return shown + alerts


async def secret_reminder(s: Scenario, allie: Child) -> None:
    await say_at_the_wall(s, allie, "remind me to wrap dad's present at 3")


# ----- KT1: privacy scopes ----------------------------------------------------------------------


async def test_a_parent_sees_nothing_of_just_me(wall: Scenario) -> None:
    allie = allie_tween(wall)
    await secret_reminder(wall, allie)  # her reminders are "just me" by default
    (row,) = wall.app.db.query("SELECT privacy_scope FROM child_reminders")
    assert row["privacy_scope"] == "just_me"
    column = her_column(wall)
    assert column is not None
    assert "Reminders" not in [s.title for s in column.sections]  # no section, no count
    clock.freeze(datetime(2028, 3, 21, 15, 5, tzinfo=PACIFIC))
    assert reminders_on_the_wall(wall) == []
    said = her_today(jobs(wall), allie)  # a parent's chat
    assert "present" not in said and "Reminders" not in said and "1" not in said
    svg = wall.app.services.get(keys.drawings).day_card.svg(wall.member("Erin"), date(2028, 3, 21))
    assert "present" not in svg
    moves = wall.app.services.get(keys.moves)
    for parent in ("Erin", "Husband"):
        contents = moves.exporter().export(wall.member(parent).id, set())
        assert "present" not in json.dumps(contents.files)


async def test_with_parents_and_family_show_where_they_should(wall: Scenario) -> None:
    allie = allie_tween(wall)
    await secret_reminder(wall, allie)
    privacy = wall.app.services.get(keys.tween_privacy)
    privacy.choose(allie, "reminders", "me_and_parents")  # what she kept already follows
    assert "Reminders she set: wrap dad's present" in her_today(jobs(wall), allie)
    assert reminders_on_the_wall(wall) == []  # the wall is the family's
    privacy.choose(allie, "reminders", "family")
    assert reminders_on_the_wall(wall) == ["Wrap dad's present"]
    await say_at_the_wall(wall, allie, "remind me to pack my bag at 4")
    (newest,) = wall.app.db.query(
        "SELECT privacy_scope FROM child_reminders WHERE words = 'pack my bag'"
    )
    assert newest["privacy_scope"] == "family"


async def test_a_school_age_childs_things_stay_the_familys(wall: Scenario) -> None:
    erin = wall.member("Erin")
    ben = wall.app.store.create_child(
        erin, "Ben", date(2021, 1, 4), guardians=adults(wall.app.store)
    )
    children = wall.app.services.get(keys.children)
    children.turn_on(erin, ben.id, "school")
    assert wall.app.services.get(keys.tween_privacy).scope_for(ben.id, "reminders") == "family"


async def test_her_privacy_page_lists_every_kind(wall: Scenario) -> None:
    allie = allie_tween(wall)
    await secret_reminder(wall, allie)
    privacy = wall.app.services.get(keys.tween_privacy)
    privacy.log_safety(allie.id, "A walk to Priya's was late", "Erin")
    async with web_client(wall) as client:
        await frame(wall, client)
        page = unescape((await client.get(f"/wall/privacy?member={allie.id}")).text)
        talk = unescape((await client.get(f"/wall/talk?member={allie.id}")).text)
    for label in ("My reminders", "My lists", "My jobs", "My calendar", "My chat with Themi"):
        assert label in page
    assert "Trips on my own" in page and "Me and my parents, for safety" in page
    assert "Health and doses" in page and "My parents keep these until I'm 13" in page
    kinds = [w for _, w in wall.app.services.get(keys.children).kept_about(allie)]
    assert "the reminders you ask for" in kinds
    for words in kinds:
        assert words[:1].upper() + words[1:] in page
    assert "A walk to Priya's was late, to Erin" in page
    assert "present" not in page  # kinds, never the records
    assert "Who can see what" in talk


async def test_her_talk_isnt_left_on_the_sheet_for_whoever_taps_next(wall: Scenario) -> None:
    allie = allie_tween(wall)
    await secret_reminder(wall, allie)
    talk = jobs(wall).talk
    assert any("present" in line.text for line in talk.lines(allie.id))  # she just said it
    clock.advance(timedelta(minutes=3))
    assert talk.lines(allie.id) == []


# ----- KT2: her reminders and lists --------------------------------------------------------------


async def test_she_makes_a_list_with_a_scope(wall: Scenario) -> None:
    allie = allie_tween(wall)
    talk = jobs(wall).talk
    assert talk.answer(allie, "Make a list called sleepover") == (
        "Okay. Your sleepover list is ready. Say what to add."
    )
    assert talk.answer(allie, "add snacks to my sleepover list") == (
        "Added snacks to your sleepover list."
    )
    talk.answer(allie, "put sleeping bag on my sleepover list")
    assert talk.answer(allie, "what's on my sleepover list?") == (
        "Your sleepover list: snacks, sleeping bag."
    )
    column = her_column(wall)
    assert column is not None  # lists are the family's to start with
    shown = {s.title: [i.title for i in s.items] for s in column.sections}
    assert shown["Sleepover"] == ["snacks", "sleeping bag"]
    talk.answer(allie, "take snacks off my sleepover list")
    talk.answer(allie, "start a gift ideas list, just for me")
    talk.answer(allie, "add a sketchbook for mom to my gift ideas list")
    (secret,) = wall.app.db.query("SELECT privacy_scope FROM child_lists WHERE name = 'gift ideas'")
    assert secret["privacy_scope"] == "just_me"
    column = her_column(wall)
    assert column is not None
    titles = [s.title for s in column.sections]
    assert "Gift ideas" not in titles and "Sleepover" in titles
    said = her_today(jobs(wall), allie)
    assert "sketchbook" not in said and "gift" not in said
    assert talk.answer(allie, "what's on my gift ideas list") == (
        "Your gift ideas list: a sketchbook for mom."
    )


async def test_a_secret_birthday_reminder_stays_out_of_the_parents_view(wall: Scenario) -> None:
    allie = allie_tween(wall)
    privacy = wall.app.services.get(keys.tween_privacy)
    privacy.choose(allie, "reminders", "family")  # she shares her reminders, but not this one
    said = jobs(wall).talk.answer(allie, "remind me to buy mom's birthday card at 3, just for me")
    assert said == "Okay. I'll show you \"buy mom's birthday card\" on the wall at 3."
    (row,) = wall.app.db.query("SELECT privacy_scope FROM child_reminders")
    assert row["privacy_scope"] == "just_me"
    clock.freeze(datetime(2028, 3, 21, 15, 5, tzinfo=PACIFIC))
    assert reminders_on_the_wall(wall) == []
    assert "birthday" not in her_today(jobs(wall), allie)


async def test_house_jobs_are_offered_at_her_age(wall: Scenario) -> None:
    from tests.scenarios.test_school import chore

    allie = allie_tween(wall)
    clean = await chore(wall, "Weekly clean of the bathroom")
    choice = next(c for c in jobs(wall).choices(allie) if c.task.id == clean.id)
    assert choice.allowed and "weekly clean" in choice.note
    erin = wall.member("Erin")
    ben = wall.app.store.create_child(
        erin, "Ben", date(2021, 1, 4), guardians=adults(wall.app.store)
    )
    wall.app.services.get(keys.children).turn_on(erin, ben.id, "school")
    younger = next(c for c in jobs(wall).choices(ben) if c.task.id == clean.id)
    assert not younger.allowed and "from age 9" in younger.note


# ----- KT5: on her own ---------------------------------------------------------------------------


def late_notes(s: Scenario) -> list[tuple[str, str]]:
    rows = s.app.db.query(
        "SELECT m.name, o.text FROM outbox o JOIN members m ON m.id = o.member_id "
        "WHERE o.kind = 'child.trip_late' ORDER BY o.id"
    )
    return [(r["name"], r["text"]) for r in rows]


async def walk_to_priyas(s: Scenario) -> Child:
    allie = allie_tween(s)
    said = jobs(s).talk.answer(allie, "I'm walking to Priya's, there by 4")
    assert said == "Okay. Tap “I'm here” when you're at Priya's, by 4:00."
    return allie


async def test_an_on_time_tap_sends_nothing(wall: Scenario) -> None:
    allie = await walk_to_priyas(wall)
    column = her_column(wall)
    assert column is not None
    (section,) = [s for s in column.sections if s.title == "On my own"]
    (item,) = section.items
    assert (item.title, item.sub) == ("I'm here", "by 4 pm")
    assert "Priya" not in item.title + item.sub  # where she's going isn't on the family's wall
    clock.freeze(datetime(2028, 3, 21, 15, 58, tzinfo=PACIFIC))
    await tap(wall, item.key)
    clock.freeze(datetime(2028, 3, 21, 16, 30, tzinfo=PACIFIC))
    await wall.run_periodic("tween.trips")
    assert late_notes(wall) == []
    assert wall.app.services.get(keys.tween_privacy).safety_log(allie.id) == []


async def test_a_late_one_sends_one_note_to_the_parent_at_home(wall: Scenario) -> None:
    allie = await walk_to_priyas(wall)
    clock.freeze(datetime(2028, 3, 21, 16, 14, tzinfo=PACIFIC))
    await wall.run_periodic("tween.trips")
    assert late_notes(wall) == []  # inside the 15 minutes' grace
    clock.freeze(datetime(2028, 3, 21, 16, 16, tzinfo=PACIFIC))
    for _ in range(2):
        await wall.run_periodic("tween.trips")
    note = "No “I'm here” yet from Allie's walk to Priya's. She planned to be there by 4:00."
    assert late_notes(wall) == [("Erin", note)]
    (logged,) = wall.app.services.get(keys.tween_privacy).safety_log(allie.id)
    assert (logged.what, logged.sent_to) == ("A walk to Priya's was late", "Erin")
    await wall.app.outbox.flush()
    await wall.tap("Erin", "She's fine")
    assert jobs(wall).trips.open_for(allie.id) == []


async def test_the_grace_is_a_parents_setting(wall: Scenario) -> None:
    from themi_home.tween import TweenSettings

    wall.app.store.save_household(wall.member("Erin"), TweenSettings, trip_grace_minutes=5)
    await walk_to_priyas(wall)
    clock.freeze(datetime(2028, 3, 21, 16, 6, tzinfo=PACIFIC))
    await wall.run_periodic("tween.trips")
    assert len(late_notes(wall)) == 1


def test_no_location_is_read_anywhere() -> None:
    from pathlib import Path

    import themi_home.tween_trips as trips

    source = Path(trips.__file__).read_text().casefold()
    for word in ("latitude", "longitude", "geolocation", "gps", "lat=", "lon="):
        assert word not in source.replace("no location", "")


# ----- KT6: projects and focus -------------------------------------------------------------------


async def volcano(s: Scenario) -> Child:
    allie = allie_tween(s)
    talk = jobs(s).talk
    assert talk.answer(allie, "New project: volcano model, due April 10") == (
        "Okay: volcano model, due Mon Apr 10. What are its steps? Say 'add a step to volcano "
        "model: what to do by when'."
    )
    assert talk.answer(allie, "add a step to volcano model: build the cone by Friday") == (
        "Added: build the cone, by Fri Mar 24."
    )
    talk.answer(allie, "add a step to volcano model: paint it by April 3")
    return allie


async def test_steps_with_her_dates(wall: Scenario) -> None:
    allie = await volcano(wall)
    talk = jobs(wall).talk
    assert talk.answer(allie, "what's next for volcano model?") == (
        "Next for volcano model: build the cone, by Fri Mar 24."
    )
    assert talk.answer(allie, "build the cone is done") == "Done: build the cone."
    assert talk.answer(allie, "what's next for volcano model") == (
        "Next for volcano model: paint it, by Mon Apr 3."
    )
    column = her_column(wall)
    assert column is not None
    shown = {s.title: [(i.title, i.sub) for i in s.items] for s in column.sections}
    assert shown["Projects"] == [("paint it", "volcano model · by Mon")]


async def test_no_reminder_unasked(wall: Scenario) -> None:
    allie = await volcano(wall)
    for day in (23, 24, 25):
        clock.freeze(datetime(2028, 3, day, 16, 0, tzinfo=PACIFIC))
        for job in ("school.slips", "school.seasons", "tween.trips"):
            await wall.run_periodic(job)
    assert wall.app.db.query("SELECT * FROM child_reminders") == []
    assert wall.app.db.query("SELECT * FROM outbox WHERE member_id = ?", (allie.id,)) == []
    board = wall.app.services.get(keys.taskboard)
    assert board.open_for(wall.app.store.get_member(allie.id)) == []
    assert [a for a in WallView(wall.app.services).alerts() if a.kind == "reminder"] == []


async def test_a_focus_session_at_the_wall_as_her(wall: Scenario) -> None:
    allie = await volcano(wall)
    (project,) = jobs(wall).projects.projects(allie.id, "her")
    step = project.steps[0]
    async with web_client(wall) as client:
        await frame(wall, client)
        page = await client.get("/wall")
        csrf = page.text.split('"X-CSRF-Token": "')[1].split('"')[0]
        sheet = unescape((await client.get(f"/wall/focus?member={allie.id}")).text)
        assert "build the cone" in sheet
        sent = await client.post(
            "/wall/focus/start",
            data={"csrf": csrf, "member": str(allie.id), "what": f"step:{step.id}",
                  "mode": "silent", "minutes": "25"},
        )  # fmt: skip
        assert sent.status_code == 200
    body_double = wall.app.services.get(keys.body_double)
    session = body_double.current(wall.app.store.get_member(allie.id))
    assert session is not None and session.label == "build the cone"
    (row,) = wall.app.db.query("SELECT energy_level FROM body_double_sessions")
    assert row["energy_level"] is None  # her sessions aren't read


# ----- KT7: her dinner night ---------------------------------------------------------------------


def dinner_night(s: Scenario, *grants: str) -> Child:
    from tests.fixtures.cookbook import load
    from themi_home.school import SchoolSettings

    load(s.app.services)
    allie = allie_tween(s, *grants)
    s.app.store.save_household(s.member("Erin"), SchoolSettings, recipe_night="Thursday")
    return allie


def on_the_list(s: Scenario) -> list[str]:
    return sorted(i.name for i in s.app.services.get(keys.groceries).needed())


ALFREDO_NEEDS = [
    "cashews", "garlic cloves", "ground nutmeg", "lemon juice", "mild/yellow miso",
    "onion powder",
]  # fmt: skip


async def test_without_the_grant_nothing_is_added(wall: Scenario) -> None:
    allie = dinner_night(wall)
    said = jobs(wall).talk.answer(allie, "For my dinner night I'll make the alfredo sauce")
    assert said.startswith("Alfredo Sauce for your dinner night, Thursday. It needs cashews,")
    assert said.endswith("ask a grown-up to add them to the list.")
    await jobs(wall).talk.settle()
    assert on_the_list(wall) == []
    assert wall.app.db.query("SELECT * FROM pending_actions") == []
    told = her_today(jobs(wall), allie)  # what her parents see
    assert "Her dinner night (Thursday): Alfredo Sauce; it needs cashews," in told
    assert "not on the list" in told


async def test_with_the_grant_what_it_needs_goes_on_the_list(wall: Scenario) -> None:
    allie = dinner_night(wall, "safeway_list")
    await say_at_the_wall(wall, allie, "I'll make alfredo sauce for dinner night")
    assert on_the_list(wall) == ALFREDO_NEEDS  # not the salt, water or pepper
    (action,) = wall.app.db.query("SELECT * FROM pending_actions")
    assert action["category"] == "grocery_list_add" and action["status"] == "done"
    assert action["member_id"] == allie.id  # through the trust tiers, as her
    assert "not on the list" not in her_today(jobs(wall), allie)
    again = jobs(wall).talk.answer(allie, "my dinner night is alfredo sauce")
    assert again == "Alfredo Sauce for your dinner night, Thursday. We have what it needs."


def read_as(recipe: object) -> dict:
    from themi_home.recipe_groceries import read_line

    lines = [read_line(i.text) for i in recipe.ingredients]  # type: ignore[attr-defined]
    return {"lines": [{"n": n, "item": i.item, "quantity": "", "unit": "", "note": "",
                       "optional": i.optional, "staple": i.staple}
                      for n, i in enumerate(lines, start=1)]}  # fmt: skip


async def test_the_cook_screen_carries_her_name(wall: Scenario) -> None:
    from themi_home.cooking_screen import draw

    allie = dinner_night(wall)
    jobs(wall).talk.answer(allie, "for my dinner night I'll make alfredo sauce")
    clock.freeze(datetime(2028, 3, 23, 14, 0, tzinfo=PACIFIC))  # Thursday, before 3 pm
    recipes = wall.app.services.get(keys.recipes)
    alfredo = next(r for r in recipes.all() if r.name == "Alfredo Sauce")
    ranch = next(r for r in recipes.all() if r.name == "Silken Tofu Ranch Dressing")
    cooking = wall.app.services.get(keys.cooking)
    for recipe in (alfredo, ranch):  # starting reads its lines once (RC2a)
        wall.primary.queue_structured(read_as(recipe))
    session = await cooking.start(wall.member("Erin"), alfredo)
    state = draw(cooking, session, alfredo, wall.member("Erin"))
    assert state["with_her"] == "Allie" and state["her_dinner"] is True
    await cooking.finish(session)
    other = await cooking.start(wall.member("Erin"), ranch)  # not hers, before 3 pm
    assert "with_her" not in draw(cooking, other, ranch, wall.member("Erin"))


# ----- KT8: savings goals ------------------------------------------------------------------------


def allowance(s: Scenario) -> None:
    from themi_home.tween import TweenSettings

    s.app.store.save_household(s.member("Erin"), TweenSettings, allowance=True)


async def test_the_jar_is_off_by_default(wall: Scenario) -> None:
    from themi_home.tween import TweenSettings

    assert TweenSettings().allowance is False
    allie = allie_tween(wall)
    talk = jobs(wall).talk
    for said in ("I'm saving for a skateboard, $60", "I put in $5", "how's my jar?"):
        assert talk.answer(allie, said) == "You can ask me what needs doing."
    assert wall.app.db.query("SELECT * FROM child_money") == []
    privacy = wall.app.services.get(keys.tween_privacy)
    assert "money" not in [kind for kind, _, _ in privacy.choices(allie.id)]
    assert "Saving" not in her_today(jobs(wall), allie)


async def test_a_jar_with_her_goal(wall: Scenario) -> None:
    allowance(wall)
    allie = allie_tween(wall)
    talk = jobs(wall).talk
    assert talk.answer(allie, "how's my jar?").startswith("Your jar's empty.")
    assert talk.answer(allie, "I'm saving for a skateboard, $60") == (
        "Saving for a skateboard: $0 of $60. $60 to go."
    )
    assert talk.answer(allie, "I put in $25") == "Saving for a skateboard: $25 of $60. $35 to go."
    assert talk.answer(allie, "I spent $2.50") == (
        "Saving for a skateboard: $22.50 of $60. $37.50 to go."
    )
    assert talk.answer(allie, "I took out $100") == "Your jar has $22.50."
    assert talk.answer(allie, "add $37.50 to my jar") == "You've got it: $60 for a skateboard."
    assert jobs(wall).lists.lists(allie.id, "her") == []  # "add ... to my jar" isn't a list
    # With her parents, to start with: on her day, not on the wall
    assert "Saving for a skateboard: $60 of $60" in her_today(jobs(wall), allie)
    column = her_column(wall)
    assert column is not None and "My jar" not in [s.title for s in column.sections]
    privacy = wall.app.services.get(keys.tween_privacy)
    privacy.choose(allie, "money", "family")
    column = her_column(wall)
    assert column is not None
    (jar,) = [s for s in column.sections if s.title == "My jar"]
    assert [(i.title, i.sub) for i in jar.items] == [("A skateboard", "$60 of $60")]


async def test_no_path_from_a_job_to_money(wall: Scenario) -> None:
    from tests.scenarios.test_school import chore

    clock.freeze(datetime(2028, 3, 21, 15, 30, tzinfo=PACIFIC))  # after school
    allowance(wall)
    allie = allie_tween(wall, "tick")
    jobs(wall).talk.answer(allie, "I'm saving for a book, $12")
    birds = await chore(wall, "Feed the birds", "Husband")
    board = wall.app.services.get(keys.taskboard)
    await board.reschedule(birds.id, date(2028, 3, 21))
    jobs(wall).choose(wall.member("Erin"), allie.id, [birds.id])
    await tap(wall, f"task-{birds.id}")
    run = wall.app.db.one("SELECT done_by FROM task_runs WHERE task_id = ?", (birds.id,))
    assert run is not None and run["done_by"] == allie.id  # her tick counted as a tick
    (row,) = wall.app.db.query("SELECT * FROM child_money")
    assert row["saved_cents"] == 0  # a ticked job earns nothing
    columns = {c["name"] for c in wall.app.db.query("PRAGMA table_info(child_money)")}
    assert not columns & {"task_id", "job_id", "reward", "points"}
    tools = {t.name for t in wall.app.services.tools.specs()}
    assert not {t for t in tools if "allowance" in t or "money" in t or "jar" in t}
