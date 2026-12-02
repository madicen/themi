"""F68a (idea #302): conversation mode can always look things up on the web. Erin's
"Ishmael by Daniel Quinn" got "I hear you.", and "You were supposed to look up the book"
got "I can't check the web for you myself", though web search was set up. CV1: the chat
reply is gone, and the agent with tools (its web group) looks things up instead."""

from __future__ import annotations

from tests.fakes.search import FakeSearch
from tests.scenarios.harness import Scenario
from tests.scenarios.test_conversation_mode import chat_on, queue_nothing_picked_out
from themi.ai.types import CallKind, ToolResult
from themi.core import keys
from themi.core.wording import LOOK_UP_OFFER
from themi.standard.web_search import DAILY_CAP

WIKI = "https://en.wikipedia.org/wiki/Ishmael_(novel)"
BOOK = (
    "Ishmael is a 1992 philosophical novel by Daniel Quinn, in which a gorilla teaches a "
    "man about captivity and the stories cultures tell."
)
ANSWER = (
    "Ishmael is a 1992 novel by Daniel Quinn: a gorilla who can talk teaches a man about "
    "the stories cultures tell themselves (Wikipedia). Want it on a list? Michael's "
    "Christmas wish list, or a new one like Books to read?"
)


def chats(scenario: Scenario) -> list:
    return [r for r in scenario.primary.requests if r.kind is CallKind.INTERACTIVE]


def results(request) -> list[str]:  # type: ignore[no-untyped-def]
    return [
        str(b.content) for m in request.messages for b in m.content if isinstance(b, ToolResult)
    ]


def tools_run(scenario: Scenario) -> list[tuple[str, str]]:
    rows = scenario.app.db.query(
        "SELECT r.groups, t.name FROM reply_tools t JOIN replies r ON r.id = t.reply_id"
    )
    return [(r["groups"], r["name"]) for r in rows]


async def test_idea_302_a_book_named_is_looked_up_and_offered_for_a_list(
    scenario: Scenario, fake_search: FakeSearch
) -> None:
    fake_search.result("Ishmael Daniel Quinn", "Ishmael (novel) - Wikipedia", WIKI, BOOK)
    await chat_on(scenario)
    scenario.primary.queue_tool_call("search_web", {"query": "Ishmael Daniel Quinn book"})
    scenario.primary.queue_text(ANSWER)
    queue_nothing_picked_out(scenario)
    assert await scenario.say("Erin", "Ishmael by Daniel Quinn") == [ANSWER]
    first, second = chats(scenario)[:2]
    assert {"search_web", "read_web_page", "add_to_list"} <= {t.name for t in first.tools}
    assert "Something named with nothing asked" in first.system  # CV1: the web module's rule
    assert '<data source="web">' in results(second)[-1] and WIKI in results(second)[-1]
    assert fake_search.count("search") == 1
    [(groups, name)] = tools_run(scenario)
    assert name == "search_web" and "web" in groups
    # Her answer to "which list?" goes to the tool agent, which adds it.
    scenario.primary.queue_tool_call("create_list", {"name": "Books to read", "personal": False})
    scenario.primary.queue_tool_call(
        "add_to_list", {"items": ["Ishmael by Daniel Quinn"], "list": "Books to read"}
    )
    scenario.primary.queue_text("Added.")
    replies = await scenario.say("Erin", "a new one, Books to read")
    assert replies[0].startswith("Ishmael by Daniel Quinn for Books to read")  # its card
    lists = scenario.app.db.query("SELECT name FROM lists")
    assert [r["name"] for r in lists] == ["Books to read"]


async def test_any_question_about_the_world_is_looked_up(
    scenario: Scenario, fake_search: FakeSearch
) -> None:
    """Not only books: a plain question gets searched and answered from the results."""
    fake_search.result(
        "baking soda vs baking powder",
        "Baking soda vs baking powder",
        "https://example.org/leaveners",
        "Baking soda needs an acid to react; baking powder carries its own acid.",
    )
    await chat_on(scenario)
    scenario.primary.queue_tool_call("search_web", {"query": "baking soda vs baking powder"})
    scenario.primary.queue_text("Baking powder has its own acid; soda needs one in the mix.")
    queue_nothing_picked_out(scenario)
    replies = await scenario.say(
        "Erin", "honestly what's the difference between baking soda and baking powder anyway"
    )
    assert replies == ["Baking powder has its own acid; soda needs one in the mix."]
    assert "Baking soda needs an acid" in results(chats(scenario)[1])[-1]
    assert not scenario.app.db.query("SELECT id FROM list_items")


async def test_a_chat_lookup_keeps_the_days_cap(
    scenario: Scenario, fake_search: FakeSearch
) -> None:
    for _ in range(DAILY_CAP):
        scenario.app.db.execute(
            "INSERT INTO web_lookups (member_id, kind, created_at) "
            "VALUES (NULL, 'search', '2026-10-21T16:00:00+00:00')"
        )
    await chat_on(scenario)
    scenario.primary.queue_tool_call("search_web", {"query": "Ishmael Daniel Quinn"})
    scenario.primary.queue_text("Today's lookups are used up, so I can't say yet.")
    queue_nothing_picked_out(scenario)
    await scenario.say("Erin", "Ishmael by Daniel Quinn")
    assert "web lookups are used up" in results(chats(scenario)[1])[-1]
    assert fake_search.count("search") == 0


async def test_cant_check_the_web_becomes_the_offer(
    scenario: Scenario, fake_search: FakeSearch
) -> None:
    await chat_on(scenario)
    scenario.primary.queue_text(
        "Sounds like a big one. I can't check the web for you myself, but Goodreads "
        "usually has a good summary."
    )
    queue_nothing_picked_out(scenario)
    replies = await scenario.say("Erin", "it's a book my friend recommended")
    assert replies == [f"Sounds like a big one. {LOOK_UP_OFFER}"]


async def test_without_a_search_backend_there_is_no_lookup(scenario: Scenario) -> None:
    web = scenario.app.services.maybe(keys.web_search)
    assert web is None or web.backend is None
    await chat_on(scenario)
    scenario.primary.queue_text("I can't check the web from here.")
    assert await scenario.say("Erin", "it's a book my friend recommended") == [
        "I can't check the web from here."
    ]
    # The web tools stay offered (they say how to set a backend up), but no offer is added.
    assert "search_web" in {t.name for t in chats(scenario)[0].tools}


async def test_you_were_supposed_to_look_it_up_goes_to_the_agent(
    scenario: Scenario, fake_search: FakeSearch
) -> None:
    await chat_on(scenario)
    scenario.primary.queue_text("Looking now.")
    await scenario.say("Erin", "You were supposed to look up the book, tell me about it")
    assert "search_web" in {t.name for t in scenario.primary.requests[0].tools}
