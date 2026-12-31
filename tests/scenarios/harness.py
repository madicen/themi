"""Run Themi end to end and drive it like a person would.

The whole app is built with `build_app`, exactly as in production, against:
- a seeded family (Erin and her husband, both paired with Telegram),
- the fake Telegram Bot API,
- scripted AI models (`scenario.primary`, `scenario.fallback`),
- the fake Google OAuth endpoints (`scenario.google`), when the test asks for them,
- a frozen clock starting Wednesday 21 October 2026, 09:00 Pacific.

    async def test_hello(scenario):
        scenario.primary.queue_text("Hi Erin!")
        assert await scenario.say("Erin", "hello") == ["Hi Erin!"]

Every member's chain for every AI task is primary, then fallback.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator, Callable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.carriers import FakeCarriers
from tests.fakes.catgenie import FakeCatGenie
from tests.fakes.cozyla import FakeCozyla
from tests.fakes.flights import FakeFlights
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.gdocs_api import FakeGdocs
from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.gsheets_api import FakeGsheets
from tests.fakes.gtasks_api import FakeGtasks
from tests.fakes.home_assistant import FakeHomeAssistant
from tests.fakes.home_connect import FakeHomeConnect
from tests.fakes.keep import FakeKeep
from tests.fakes.ourgroceries import FakeOurGroceries
from tests.fakes.people_api import FakePeople
from tests.fakes.rates import FakeRates
from tests.fakes.roborock import FakeRoborock
from tests.fakes.scripted_provider import ScriptedProvider
from tests.fakes.search import FakeSearch
from tests.fakes.server_runner import FakeRunner
from tests.fakes.smarthq import FakeSmartHQ
from tests.fakes.spotify import FakeSpotify
from tests.fakes.telegram_api import BOT_TOKEN, FakeTelegram, markup
from tests.fakes.thinq import FakeThinq
from tests.fakes.travel import FakeTravel
from tests.fakes.tuya import FakeTuya
from tests.fakes.weather import FakeWeather
from tests.fakes.wiring import connector_options, family_modules, wall_list
from tests.fixtures.family import SeededFamily
from themi import clock
from themi.accounts import Member
from themi.ai import Capabilities, PermanentError
from themi.ai.adapters import AdapterConfig
from themi.ai.router import ProviderFactory
from themi.ai.settings import AITask, RouteEntry
from themi.app import App, build_app
from themi.channels.telegram import TelegramChannel
from themi.config import Template
from themi.modules import Module
from themi.storage.secrets import Secret

START = datetime(2026, 10, 21, 9, 0, tzinfo=ZoneInfo("America/Los_Angeles"))
GROUP_CHAT = -5001  # a Telegram group with the family (34b)


async def _no_sleep(seconds: float) -> None:
    return None


UNKNOWN_TO_THEMI = 99_999  # a message id Themi never heard back (F49a)


class ModelBank:
    """Hands the router one ScriptedProvider per model name."""

    def __init__(self) -> None:
        self.providers: dict[str, ScriptedProvider] = {}

    def __call__(self, config: AdapterConfig) -> ScriptedProvider:
        if config.kind in ("anthropic", "gemini") and config.api_key is None:
            raise PermanentError(f"{config.kind} needs an API key")  # as build_provider would
        return self[config.resolved_model]

    def __getitem__(self, model: str) -> ScriptedProvider:
        if model not in self.providers:
            self.providers[model] = ScriptedProvider(
                name="scripted",
                model=model,
                capabilities=Capabilities(audio=True, images=True, pdfs=True),
                structured_with=_background_defaults,
            )
        return self.providers[model]


def _background_defaults(system: str) -> dict[str, Any] | None:
    """What a background check answers when a test scripts nothing for it: F75b's "is this
    weight in the guide under another name?" finds nothing the same. Everything else still
    fails loudly when unscripted."""
    from themi_home.gram_weights import SAME_SYSTEM

    return {"names": []} if system == SAME_SYSTEM else None


class Scenario:
    def __init__(
        self,
        family: SeededFamily,
        telegram: FakeTelegram,
        google: FakeGoogle | None = None,
        gmail: FakeGmail | None = None,
        ourgroceries: FakeOurGroceries | None = None,
        gcal: FakeGcal | None = None,
        cozyla: FakeCozyla | None = None,
        travel: FakeTravel | None = None,
        *,
        home_connect: FakeHomeConnect | None = None,
        spotify: FakeSpotify | None = None,
        thinq: FakeThinq | None = None,
        roborock: FakeRoborock | None = None,
        home_assistant: FakeHomeAssistant | None = None,
        tuya: FakeTuya | None = None,
        catgenie: FakeCatGenie | None = None,
        smarthq: FakeSmartHQ | None = None,
        gtasks: FakeGtasks | None = None,
        people: FakePeople | None = None,
        keep: FakeKeep | None = None,
        runner: FakeRunner | None = None,
        search: FakeSearch | None = None,
        gdocs: FakeGdocs | None = None,
        gsheets: FakeGsheets | None = None,
        weather: FakeWeather | None = None,
        rates: FakeRates | None = None,
        carriers: FakeCarriers | None = None,  # PT4
        flights: FakeFlights | None = None,  # FL1
        two_homes: bool = False,  # HH18
        santa: bool = False,  # SN1: the Santa module, which the template doesn't have
        new_year: bool = False,  # NY1
        real_models: bool = False,
        provider_factory: ProviderFactory | None = None,
        tool_routing: str = "groups",
        hedge_after: float | None = None,
        modules: list[Module] | None = None,  # CR12: another template's modules
        template: Template | None = None,
    ) -> None:
        """`real_models`: the router builds real adapters from each member's AI settings and
        retries with real waits (the evals); otherwise every model is a ScriptedProvider.
        `hedge_after`: off unless asked for, so a scripted slow call stays slow (P2b)."""
        self.family = family
        self.telegram = telegram
        self.google = google
        self.gmail = gmail
        self.gcal = gcal  # F80h: the evals' calendar and travel setup
        self.travel = travel
        self.flights = flights  # FL1
        self.models = ModelBank()
        self.cozyla = cozyla
        self.cozyla_list = wall_list(cozyla) if cozyla else 0  # the synced list's id
        clients = connector_options(
            google=google,
            gmail=gmail,
            gcal=gcal,
            gtasks=gtasks,
            people=people,
            gdocs=gdocs,
            gsheets=gsheets,
            ourgroceries=ourgroceries,
            cozyla=cozyla,
            travel=travel,
            search=search,
            home_connect=home_connect,
            spotify=spotify,
            thinq=thinq,
            roborock=roborock,
            home_assistant=home_assistant,
            tuya=tuya,
            catgenie=catgenie,
            smarthq=smarthq,
            keep=keep,
            weather=weather,
            rates=rates,
            carriers=carriers,
            flights=flights,
            santa=santa,
            new_year=new_year,
            two_homes=two_homes,
            timezone=family.family.timezone,
        )
        self.app: App = build_app(
            family.db,
            family.store.cipher,
            lambda store: TelegramChannel.from_token(
                Secret(BOT_TOKEN),
                store,
                None,
                base_url=telegram.base_url,
                base_file_url=telegram.base_file_url,
                poll_timeout=0,
                sleep=_no_sleep,
            ),
            provider_factory=(provider_factory if real_models else self.models),
            sleep=asyncio.sleep if real_models else _no_sleep,
            tool_routing=tool_routing,
            control_dir=runner.folder if runner else None,
            hedge_after=hedge_after,
            modules=family_modules(clients) if modules is None else modules,
            template=template,
        )
        if not real_models:
            for member in {m.id: m for m in (family.erin, family.husband)}.values():
                self.use_scripted_models(member)
        self.app.services.site_url = "http://themi.test"

    # ----- setup --------------------------------------------------------------

    def use_scripted_models(self, member: Member) -> None:
        ai = self.app.ai_settings
        primary = ai.add_backend(member, member.id, "Primary", "ollama", model="primary")
        fallback = ai.add_backend(member, member.id, "Fallback", "ollama", model="fallback")
        for task in AITask:
            ai.set_chain(member, member.id, task, [RouteEntry(primary.id), RouteEntry(fallback.id)])

    def clear_ai_settings(self, member: Member) -> None:
        """Back to a brand-new member's state (Gemini free tier, no key yet)."""
        for backend in self.app.ai_settings.backends(member.id):
            self.app.ai_settings.remove_backend(member, backend.id)

    async def start(self) -> None:
        clock.freeze(START)
        await self.app.channel.start()
        await self.app.channel.publish_commands(self.app.services.command_menu())

    async def stop(self) -> None:
        await self.app.channel.stop()

    @property
    def primary(self) -> ScriptedProvider:
        return self.models["primary"]

    @property
    def fallback(self) -> ScriptedProvider:
        return self.models["fallback"]

    def member(self, name: str) -> Member:
        # by id, not `member_by_name`: that leaves out a member held after a move (MG8), and
        # a test still talks as her
        found = self.app.db.scalar(
            "SELECT id FROM members WHERE name = ? AND kind != 'child'", (name,)
        )
        assert found is not None, name
        member = self.app.store.get_member(found)
        assert member.telegram_user_id is not None
        return member

    # ----- acting like a person -----------------------------------------------

    async def _collect(self, name: str, act: Callable[[int], object]) -> list[str]:
        chat = self.member(name).telegram_user_id
        assert chat is not None
        before = len(self.telegram.sent_texts(chat))
        act(chat)
        await self.app.channel.poll_once()
        return self.telegram.sent_texts(chat)[before:]

    async def say(self, name: str, text: str, reply_to_text: str | None = None) -> list[str]:
        """Send a message as `name`; returns Themi's replies to it. With `reply_to_text`, it
        uses Telegram's Reply on Themi's latest message with exactly that text."""
        reply_to = None
        if reply_to_text is not None:
            row = self.app.db.one(
                "SELECT telegram_message_id FROM message_log WHERE member_id = ? "
                "AND direction = 'out' AND text = ? ORDER BY id DESC LIMIT 1",
                (self.member(name).id, reply_to_text),
            )
            assert row is not None, f"Themi never sent {reply_to_text!r} to {name}"
            reply_to = row["telegram_message_id"]
        return await self._collect(
            name, lambda chat: self.telegram.send_text(chat, text, reply_to=reply_to)
        )

    async def voice(self, name: str, audio: bytes = b"OggS-voice", seconds: int = 4) -> list[str]:
        return await self._collect(
            name, lambda chat: self.telegram.send_voice(chat, audio, duration=seconds)
        )

    async def picture(
        self, name: str, data: bytes = b"JPEG-picture", caption: str = "", album: str = ""
    ) -> list[str]:
        """F34g: a photo sent in chat, with its caption (F34mb: one of an album's)."""
        return await self._collect(
            name,
            lambda chat: self.telegram.send_photo(chat, data, caption=caption, media_group=album),
        )

    async def document(
        self, name: str, data: bytes, mime_type: str = "application/pdf", caption: str = ""
    ) -> list[str]:
        """F29hb: a file sent in chat (a PDF; F34g's image sent as a file)."""
        return await self._collect(
            name,
            lambda chat: self.telegram.send_image_file(
                chat, data, mime_type=mime_type, caption=caption
            ),
        )

    async def album(
        self, name: str, *pictures: bytes, caption: str = "", caption_on: int = 0
    ) -> list[str]:
        """F34mb: an album of photos sent at once (one update each, fetched together), its
        caption on picture `caption_on`."""

        def send(chat: int) -> None:
            for n, data in enumerate(pictures):
                words = caption if n == caption_on else ""
                self.telegram.send_photo(chat, data, caption=words, media_group="album-1")

        return await self._collect(name, send)

    async def tap(self, name: str, label: str) -> list[str]:
        """Tap the most recent button labelled `label` in `name`'s chat (an edit's
        buttons replace the message's own)."""
        chat = self.member(name).telegram_user_id
        for method, params in reversed(
            self.telegram.calls_in_order(
                "sendMessage", "editMessageText", "sendPhoto", "editMessageCaption"
            )
        ):
            if int(params["chat_id"]) != chat or not markup(params):
                continue
            for button in (b for row in markup(params)["inline_keyboard"] for b in row):
                if button["text"] == label:
                    token = button["callback_data"]
                    message_id = (
                        int(params["message_id"])
                        if method.startswith("edit")
                        else self._message_id_for(params)
                    )
                    return await self._collect(
                        name, lambda c, t=token, m=message_id: self.telegram.tap(c, t, m)
                    )
        raise AssertionError(f"no button {label!r} was sent to {name}")

    def _message_id_for(self, params: dict) -> int:
        text = params["text"] if "text" in params else f"[picture] {params['caption']}".strip()
        row = self.app.db.one(
            "SELECT telegram_message_id FROM message_log WHERE direction = 'out' AND text = ? "
            "ORDER BY id DESC LIMIT 1",
            (text,),
        )
        assert row is not None
        # F49a: a send whose answer was lost is logged with no id; the tap carries its own.
        return row["telegram_message_id"] or UNKNOWN_TO_THEMI

    async def react(self, name: str, emoji: str, to_text: str | None = None) -> list[str]:
        """React to Themi's latest message to `name` (or the latest with exactly `to_text`)."""
        member = self.member(name)
        rows = self.app.db.query(
            "SELECT text, telegram_message_id FROM message_log WHERE member_id = ? "
            "AND direction = 'out' ORDER BY id DESC",
            (member.id,),
        )
        target = next(r for r in rows if to_text is None or r["text"] == to_text)
        message_id = target["telegram_message_id"]
        return await self._collect(name, lambda c: self.telegram.react(c, message_id, [emoji]))

    async def change_reaction(
        self, name: str, to_text: str, new: list[str], old: list[str]
    ) -> list[str]:
        """Their reaction on the message with exactly `to_text` goes from `old` to `new` (F38c:
        a 👎 replaced, or taken back with `new=[]`)."""
        message_id = self.app.db.scalar(
            "SELECT telegram_message_id FROM message_log WHERE member_id = ? AND direction = "
            "'out' AND text = ? ORDER BY id DESC LIMIT 1",
            (self.member(name).id, to_text),
        )
        return await self._collect(name, lambda c: self.telegram.react(c, message_id, new, old))

    # ----- the family group (34b) ---------------------------------------------

    def group_texts(self) -> list[str]:
        """Everything Themi has sent to the family group so far."""
        return self.telegram.sent_texts(GROUP_CHAT)

    async def _in_group(self, act: Callable[[], object]) -> list[str]:
        before = len(self.group_texts())
        act()
        await self.app.channel.poll_once()
        return self.group_texts()[before:]

    async def say_in_group(
        self, name: str, text: str, *, reply_to_text: str | None = None, user_id: int | None = None
    ) -> list[str]:
        """`name` says `text` in the group (`user_id` for someone outside the family).
        Returns what Themi said in the group. With `reply_to_text`, it's a Reply to Themi's
        latest group message with exactly that text."""
        sender = user_id if user_id is not None else self.member(name).telegram_user_id
        assert sender is not None
        reply_to = None
        if reply_to_text is not None:
            reply_to = next(
                self._message_id_for(p)
                for p in reversed(self.telegram.calls("sendMessage"))
                if int(p["chat_id"]) == GROUP_CHAT and p["text"] == reply_to_text
            )
        return await self._in_group(
            lambda: self.telegram.send_text(
                sender, text, chat_id=GROUP_CHAT, chat_type="group", reply_to=reply_to
            )
        )

    async def link_group(self) -> list[str]:
        return await self.say_in_group("Erin", "/familygroup")

    async def tap_in_group(self, name: str, label: str) -> list[str]:
        """`name` taps the latest button labelled `label` in the group."""
        user = self.member(name).telegram_user_id
        assert user is not None
        for method, params in reversed(
            self.telegram.calls_in_order("sendMessage", "editMessageText")
        ):
            if int(params["chat_id"]) != GROUP_CHAT or not params.get("reply_markup"):
                continue
            for button in (b for row in params["reply_markup"]["inline_keyboard"] for b in row):
                if button["text"] == label:
                    message_id = (
                        int(params["message_id"])
                        if method == "editMessageText"
                        else self._message_id_for(params)
                    )
                    token = button["callback_data"]
                    return await self._in_group(
                        lambda t=token, m=message_id: self.telegram.tap(
                            user, t, m, chat_id=GROUP_CHAT, chat_type="group"
                        )
                    )
        raise AssertionError(f"no button {label!r} was sent to the group")

    def group_edits(self) -> list[str]:
        return [
            p["text"]
            for p in self.telegram.calls("editMessageText")
            if int(p["chat_id"]) == GROUP_CHAT
        ]

    async def run_jobs(self) -> list[int]:
        """Run the queued background jobs that are due, as the scheduler would."""
        assert self.app.scheduler is not None
        report = await self.app.scheduler.run_due()
        return report.queued

    async def run_periodic(self, task_name: str) -> object:
        """Run one of the app's periodic tasks now, as the scheduler would."""
        task = next(t for t in self.app.periodic if t.name == task_name)
        return await task.run()

    def edits(self, name: str) -> list[dict]:
        """Edits to `name`'s messages, in order: words, or a picture's caption (DC5), as
        `text`."""
        chat = self.member(name).telegram_user_id
        return [
            {**p, "text": p.get("text", p.get("caption", ""))}
            for _, p in self.telegram.calls_in_order("editMessageText", "editMessageCaption")
            if int(p["chat_id"]) == chat
        ]

    def last_buttons(self, name: str) -> list[str]:
        chat = self.member(name).telegram_user_id
        assert chat is not None
        return [b["text"] for b in self.telegram.last_keyboard(chat)]

    async def advance(self, *, hours: float = 0, minutes: float = 0) -> list[str]:
        """Let time pass and deliver whatever became due. Returns all texts sent meanwhile
        (a picture's caption among them: DC5's morning message)."""
        before = len(self.telegram.calls_in_order("sendMessage", "sendPhoto"))
        clock.advance(timedelta(hours=hours, minutes=minutes))
        await self.app.outbox.flush()
        return [
            str(p["text"] if method == "sendMessage" else p["caption"])
            for method, p in self.telegram.calls_in_order("sendMessage", "sendPhoto")[before:]
            if method == "sendMessage" or p.get("caption")
        ]

    def pictures(self, name: str) -> list[dict]:
        """The pictures sent to `name` (DC5), each call's parameters."""
        chat = self.member(name).telegram_user_id
        return [p for p in self.telegram.calls("sendPhoto") if int(p["chat_id"]) == chat]

    # ----- looking ------------------------------------------------------------

    def today(self) -> date:
        """The family's local date now."""
        return clock.now().astimezone(START.tzinfo).date()

    def inbox(self, name: str) -> list[str]:
        """Everything Themi has sent `name` so far."""
        chat = self.member(name).telegram_user_id
        assert chat is not None
        return self.telegram.sent_texts(chat)

    def typing_shown(self, name: str) -> bool:
        chat = self.member(name).telegram_user_id
        return any(int(p["chat_id"]) == chat for p in self.telegram.calls("sendChatAction"))


@pytest.fixture
async def scenario(
    family: SeededFamily, fake_telegram: FakeTelegram, request: pytest.FixtureRequest
) -> AsyncIterator[Scenario]:
    """The full app, started, for any test layer that wants it.

    Google sign-in and linking are configured when the test also uses `fake_google`, and
    Gmail too when it uses `fake_gmail`, and the OurGroceries mirror when it uses
    `fake_ourgroceries`, and Google Calendar when it uses `fake_gcal`, and the Cozyla to-do
    sync (a "Family" list) when it uses `fake_cozyla`, and Home Connect when it uses
    `fake_home_connect`, LG ThinQ (30) when it uses `fake_thinq`, Roborock (V1) when it uses
    `fake_roborock`, Home Assistant (IN17a) when it uses `fake_home_assistant`,
    Tuya's feeders (32) when it uses `fake_tuya`, the CatGenie litter box (CG1a)
    when it uses `fake_catgenie`, the oven (OV2) when it uses `fake_smarthq`, Google Keep (GK1)
    when it uses `fake_keep`, and the control folder for updates from the website (D3a) when it uses
    `fake_runner`.
    """

    def optional(name: str) -> Any:
        return request.getfixturevalue(name) if name in request.fixturenames else None

    s = Scenario(
        family,
        fake_telegram,
        optional("fake_google"),
        optional("fake_gmail"),
        optional("fake_ourgroceries"),
        optional("fake_gcal"),
        optional("fake_cozyla"),
        optional("fake_travel"),
        home_connect=optional("fake_home_connect"),
        spotify=optional("fake_spotify"),
        thinq=optional("fake_thinq"),
        roborock=optional("fake_roborock"),
        home_assistant=optional("fake_home_assistant"),
        tuya=optional("fake_tuya"),
        catgenie=optional("fake_catgenie"),
        smarthq=optional("fake_smarthq"),
        gtasks=optional("fake_gtasks"),
        people=optional("fake_people"),
        keep=optional("fake_keep"),
        runner=optional("fake_runner"),
        search=optional("fake_search"),
        gdocs=optional("fake_gdocs"),
        gsheets=optional("fake_gsheets"),
        weather=optional("fake_weather"),
        rates=optional("fake_rates"),
        carriers=optional("fake_carriers"),
        flights=optional("fake_flights"),
        santa=bool(optional("fake_santa")),
        new_year=bool(optional("fake_new_year")),
        two_homes=bool(optional("fake_two_homes")),
    )
    await s.start()
    yield s
    await s.stop()
    _no_task_numbers(fake_telegram)


# F31b (bug #166): people read tasks by their titles, never "task 80".
TASK_NUMBER = re.compile(r"\btask\s+#?\d+\b", re.IGNORECASE)


def _no_task_numbers(telegram: FakeTelegram) -> None:
    for _, params in telegram.calls_in_order("sendMessage", "editMessageText"):
        text = str(params.get("text") or "")
        found = TASK_NUMBER.search(text)
        assert found is None, f"A task number reached a person ({found.group(0)!r}): {text!r}"
