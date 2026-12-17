"""Feedback from the chat: /bug, /idea and plain words, each with a context snapshot."""

import logging

from tests.scenarios.harness import Scenario
from themi.ai.types import ToolResult
from themi.logs import recent_logs
from themi.standard.feedback import HOW_TO, THANKS, FeedbackBook, only_a_fact

SECRET_LINE = "odd reply with key AIza" + "y" * 35


def book(scenario: Scenario) -> FeedbackBook:
    return FeedbackBook(scenario.app.db)


async def test_a_bug_report_keeps_the_conversation_and_state(scenario: Scenario) -> None:
    scenario.primary.queue_text("King sheets are on the list.")
    await scenario.say("Erin", "what's on the grocery list?")
    await scenario.say("Erin", "/pause meals today")
    # `themi run` attaches recent_logs to the root logger; here, feed it a line directly.
    recent_logs.emit(
        logging.makeLogRecord(
            {"name": "themi.test", "levelname": "WARNING", "levelno": 30, "msg": SECRET_LINE}
        )
    )

    replies = await scenario.say("Erin", "/bug it said king sheets but I removed them")
    (item,) = book(scenario).items()
    assert replies == [THANKS["bug"].format(id=item.id)]
    assert scenario.primary.requests[1:] == []  # the command doesn't call the model

    ctx = item.context
    assert (item.kind, item.text, item.status) == (
        "bug",
        "it said king sheets but I removed them",
        "new",
    )
    assert ctx["member"] == {"id": scenario.member("Erin").id, "name": "Erin", "role": "admin"}
    assert ctx["via"] == "/bug" and ctx["replied_to"] is None
    said = [(m["direction"], m["text"]) for m in ctx["conversation"]]
    assert ("in", "what's on the grocery list?") in said
    assert ("out", "King sheets are on the list.") in said
    assert ctx["settings"]["quiet hours"] == "21:30-08:00"
    assert ctx["settings"]["timezone"] == "America/Los_Angeles"
    assert ctx["ai"] and "api_key" not in str(ctx["ai"])
    assert any("[redacted]" in line for line in ctx["log"])
    assert not any(SECRET_LINE in line for line in ctx["log"])
    assert ctx["settings"]["pauses"].startswith("meals until ")
    assert ctx["local_time"].startswith("Wed 21 Oct 2026 09:")


async def test_reply_marks_the_message_that_went_wrong(scenario: Scenario) -> None:
    # CV1: a claim with no tool behind it isn't sent any more, so the message she marks
    # is one that only answered.
    scenario.primary.queue_text("King sheets go on the grocery list.")
    await scenario.say("Erin", "we need king sheets")
    scenario.primary.queue_text("Morning!")
    await scenario.say("Erin", "morning")

    await scenario.say(
        "Erin",
        "/bug this wasn't added, it was only waiting for my OK",
        reply_to_text="King sheets go on the grocery list.",
    )
    (item,) = book(scenario).items()
    replied = item.context["replied_to"]
    assert replied["text"] == "King sheets go on the grocery list."
    assert replied["kind"] == "from Themi chat"


async def test_an_idea(scenario: Scenario) -> None:
    replies = await scenario.say("Husband", "/idea a summary of the week on Sundays")
    (item,) = book(scenario).items()
    assert (item.kind, item.text) == ("idea", "a summary of the week on Sundays")
    assert replies == [THANKS["idea"].format(id=item.id)]
    assert item.context["member"]["name"] == "Husband"


async def test_the_bare_command_explains_itself_and_saves_nothing(scenario: Scenario) -> None:
    assert await scenario.say("Erin", "/bug") == [HOW_TO["bug"]]
    assert await scenario.say("Erin", "/idea") == [HOW_TO["idea"]]
    assert book(scenario).items() == []


async def test_plain_words_go_through_the_tool(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call(
        "log_feedback", {"kind": "idea", "summary": "remind me about bins on Sunday nights"}
    )
    scenario.primary.queue_text("Noted that idea, thanks!")
    replies = await scenario.say("Erin", "it would be nice if you reminded me about the bins")
    assert replies == ["Noted that idea, thanks!"]
    (item,) = book(scenario).items()
    assert (item.kind, item.text) == ("idea", "remind me about bins on Sunday nights")
    assert item.context["via"] == "plain words (log_feedback)"


async def test_open_items_are_in_the_snapshot(scenario: Scenario) -> None:
    async def archive(payload: dict, ctx: object) -> str:
        return "Archived."

    scenario.app.services.autonomy.executors.register("gmail.archive")(archive)
    await scenario.app.services.autonomy.stage(
        "email_archive_noise",
        scenario.member("Erin"),
        "Archive 3 promo emails",
        {},
        "gmail.archive",
    )
    await scenario.say("Erin", "/bug test")
    (item,) = book(scenario).items()
    assert "Waiting on you: Archive 3 promo emails" in item.context["open_items"]


async def test_the_commands_are_in_the_menu(scenario: Scenario) -> None:
    menu = dict(scenario.app.services.command_menu())
    assert "bug" in menu and "idea" in menu


async def test_a_reused_message_number_points_at_the_newest_message(scenario: Scenario) -> None:
    """The dev simulator restarts its numbering, so old rows can share a message id."""
    erin = scenario.member("Erin")
    scenario.primary.queue_text("The list is empty.")
    await scenario.say("Erin", "what's on the list?")
    latest = scenario.app.db.one(
        "SELECT telegram_message_id FROM message_log WHERE member_id = ? AND direction = 'out' "
        "ORDER BY id DESC LIMIT 1",
        (erin.id,),
    )
    assert latest is not None
    # Her earlier message (a lower row id) gets the same number, as after a restart.
    scenario.app.db.execute(
        "UPDATE message_log SET telegram_message_id = ? WHERE member_id = ? AND direction = 'in' "
        "AND text = 'what''s on the list?'",
        (latest["telegram_message_id"], erin.id),
    )
    await scenario.say("Erin", "/bug wrong", reply_to_text="The list is empty.")
    (item,) = book(scenario).items()
    assert item.context["replied_to"]["text"] == "The list is empty."


async def test_reports_never_keep_sign_in_links(scenario: Scenario) -> None:
    from tests.fixtures.web import web_client

    async with web_client(scenario):
        (reply,) = await scenario.say("Erin", "/site")
    token = reply.splitlines()[-1].rsplit("/", 1)[-1]
    await scenario.say("Erin", f"/bug the link {reply.splitlines()[-1]} looked odd")
    (item,) = book(scenario).items()
    assert token not in item.text and token not in str(item.context)
    assert "/login/[redacted]" in item.text
    assert any("/login/[redacted]" in m["text"] for m in item.context["conversation"])


async def test_busy_times_are_in_the_snapshot(scenario: Scenario) -> None:
    from datetime import time

    from themi.accounts import SYSTEM, BusyTime

    scenario.app.store.update_settings(
        SYSTEM, scenario.member("Erin").id, busy_times=[BusyTime((5, 6), time(10), time(12))]
    )
    await scenario.say("Erin", "/bug test")
    (item,) = book(scenario).items()
    assert item.context["settings"]["busy times"] == "Sat, Sun 10:00-12:00"


async def test_bug_161_a_heading_for_three_suggestions_isnt_sent(scenario: Scenario) -> None:
    """F30b: reply 292. The rewrite turned three places to look into a heading; it's
    refused, the softened reply keeps them, and a report shows both versions."""
    said = (
        "Check old bank statements or credit card charges for payments to a dental office. "
        "Insurance provider portal logs show past claims and provider names. Email searches "
        "for 'dental', 'dentist', or 'appointment' pull up old confirmations."
    )
    scenario.primary.queue_text(said)
    scenario.primary.queue_structured(
        {"text": "Options for finding past dental payments.", "options": []}
    )
    replies = await scenario.say("Erin", "How can I find the dentist's name myself?")
    assert "bank statements" in replies[-1] and "'dentist'" in replies[-1]
    await scenario.say("Erin", "/bug check that answer")
    item = book(scenario).items()[-1]
    report = book(scenario).report([item])
    assert "Gentle phrasing changed" in report and "Check old bank statements" in report


ALERT_BAR = (
    "the alert bar is still rendering over the top of the Today section on the landscape wall frame"
)


async def test_f82e_an_old_reports_text_isnt_saved_again(scenario: Scenario) -> None:
    """Bug #330: "1 minute", answering a parking question, became a copy of bug #329."""
    await scenario.say("Erin", f"/bug {ALERT_BAR}")
    scenario.primary.queue_tool_call("log_feedback", {"kind": "bug", "summary": ALERT_BAR})
    scenario.primary.queue_text("Noted, thanks.")
    await scenario.say("Erin", "1 minute")
    assert len(book(scenario).items()) == 1
    results = [
        block.content
        for message in scenario.primary.last_request.messages
        for block in message.content
        if isinstance(block, ToolResult)
    ]
    assert any("Not saved: that's report #" in r for r in results)


async def test_f82e_the_same_bug_said_again_is_saved(scenario: Scenario) -> None:
    await scenario.say("Erin", f"/bug {ALERT_BAR}")
    scenario.primary.queue_tool_call("log_feedback", {"kind": "bug", "summary": ALERT_BAR})
    scenario.primary.queue_text("Noted, thanks.")
    await scenario.say(
        "Erin", "same bug again, the alert bar is still on top of the Today section on the wall"
    )
    assert len(book(scenario).items()) == 2


# ----- F101j (bug #355): a fact isn't a report ------------------------------------------------

WHOOSH = "the Whoosh and the A.I. are our litter boxes"


def results(scenario: Scenario) -> list[str]:
    """What the last model call was told its tools did."""
    parts = [
        part
        for message in scenario.primary.requests[-1].messages
        if isinstance(message.content, (list, tuple))
        for part in message.content
    ]
    return [part.content for part in parts if isinstance(part, ToolResult)]


async def test_bug_355_a_plain_fact_is_remembered_not_reported(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call("log_feedback", {"kind": "bug", "summary": WHOOSH})
    scenario.primary.queue_tool_call(
        "remember_fact",
        {"subject": "litter boxes", "fact": "The Whoosh and the A.I. are the litter boxes.",
         "about": "household", "keywords": ""},
    )  # fmt: skip
    scenario.primary.queue_text("I'll remember: the Whoosh and the A.I. are the litter boxes.")
    await scenario.say("Husband", WHOOSH)
    assert book(scenario).items() == []
    said = results(scenario)
    assert "Save it with remember_fact" in said[0]
    assert said[1].startswith("Remembered: The Whoosh")


async def test_something_wrong_is_still_a_report_and_said_so(scenario: Scenario) -> None:
    for n, said in enumerate(("the litter box page is wrong", "the list is a mess"), start=1):
        scenario.primary.queue_tool_call("log_feedback", {"kind": "bug", "summary": said})
        scenario.primary.queue_text("Saved.")
        await scenario.say("Husband", said)
        assert [i.text for i in book(scenario).items()][-1] == said
        assert f"Bug report #{n} is saved." in results(scenario)[-1]


def test_what_only_says_what_something_is() -> None:
    for said in (
        WHOOSH,
        "The Robin is our boat.",
        "fyi Susan is Erin's aunt",
        "oh, Mochi is a cat",
    ):
        assert only_a_fact(said), said
    for said in (
        "that's a bug", "this is a bug", "the list is the wrong one", "the wall is a mess",
        "Themi, the Robin is our boat, you should know that", "is the Robin our boat?",
        "the same chore is the first one again", "it would be nice if you reminded me",
        "the Whoosh page is a blank",
    ):  # fmt: skip
        assert not only_a_fact(said), said
