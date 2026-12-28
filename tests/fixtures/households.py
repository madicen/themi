"""HH2: households that aren't ours, all on the website's chat with no Telegram at all.

- `solo`: Ash, and a child who goes by they.
- `triad`: Ada, Bea and Cal, each the others' partner, and their son Theo.
- `lodgers`: Dana and Eli, a couple, and Finn, who rents a room.
- `two_homes`: Gale and Hana, separated, each with a Themi of their own, and their child Ivo.

What a prompt does for a household that isn't two adults and a child is tested on these.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from tests.fakes.wiring import family_modules
from tests.fixtures.family import adults, be_partners, make_store
from tests.fixtures.web import csrf_of, web_client
from tests.scenarios.harness import START, ModelBank
from themi import clock
from themi.accounts import SYSTEM, Child, Member, Role
from themi.accounts.region import start_in
from themi.ai.settings import AITask, RouteEntry
from themi.app import build_app
from themi.config import load_template, parse_config, resolve_start
from themi.core import keys
from themi.modules import Module, StartReport
from themi.settings import Settings
from themi.standard.tasks import Task, TaskBoard
from themi.standard.web_chat import WebChatChannel, WebChatModule
from themi.storage.secrets import generate_key
from themi.web.auth import WebAuth
from themi_home import keys as home_keys
from themi_home.two_homes import TwoHomes, TwoHomesModule
from themi_home.two_homes_wire import PATH, Unreachable
from themi_home.wall import WallModule
from themi_home.wall_devices import WALL_COOKIE, WallDevices

BORN = date(2026, 5, 2)


class House:
    """One Themi, and the people who live with it."""

    def __init__(
        self,
        name: str,
        *adults: str,
        more: Sequence[Module] = (),
        template: str = "",
        private: bool = False,
        ready: tuple[list[Module], StartReport] | None = None,
    ) -> None:
        """`template` (TP6): on that template's own modules, as a real start resolves them
        with nothing set up, and with Private on or not; "" for the family's on the website.
        `ready`: what a real start with more set up made of it."""
        clock.freeze(START)
        self.store = make_store()
        self.store.create_family(name, "America/Los_Angeles")
        start_in(self.store, "US")  # HH12
        for adult in adults:
            role = Role.ADMIN if adult == adults[0] else Role.MEMBER
            self.store.create_member(SYSTEM, adult, role)
        self.models = ModelBank()
        modules = [m for m in family_modules() if m.name not in ("telegram", "web_chat", "wall")]
        modules += [WebChatModule(), WallModule()]
        given = {}
        if template:
            config = parse_config({"template": template, "core": {"private": private}})
            settings = Settings.from_mapping({"THEMI_SECRET_KEY": generate_key()})
            modules, report = ready or resolve_start(config, settings)
            given = {"template": load_template(template), "report": report}
        self.app = build_app(
            self.store.db,
            self.store.cipher,
            None,
            provider_factory=self.models,
            modules=[*modules, *more],
            **given,  # type: ignore[arg-type]
        )
        self.store = self.app.store
        self.app.services.site_url = "http://themi.test"
        self.chat = self.app.services.get(WebChatChannel)
        ai = self.app.ai_settings
        for adult in adults:
            member = self.chat.join(self.member(adult))
            backend = ai.add_backend(member, member.id, "Primary", "ollama", model="primary")
            for job in AITask:
                ai.set_chain(member, member.id, job, [RouteEntry(backend.id)])

    @property
    def primary(self):
        return self.models["primary"]

    @property
    def board(self) -> TaskBoard:
        return self.app.services.get(keys.taskboard)

    def member(self, name: str) -> Member:
        return next(m for m in self.store.list_members() if m.name == name)

    def child(self, name: str) -> Child:
        return next(c for c in self.store.list_children() if c.name == name)

    def partners(self, *names: str) -> None:
        be_partners(self.store, *(self.member(n) for n in names))

    # ----- acting like a person ---------------------------------------------------------------

    def inbox(self, name: str) -> list[str]:
        """What Themi has said to them."""
        return [m.text for m in self.chat.messages(self.member(name)) if m.direction == "out"]

    async def say(self, name: str, text: str) -> list[str]:
        before = len(self.inbox(name))
        await self.chat.receive(self.member(name), text)
        await self.chat.settle()
        await self.app.outbox.flush()
        return self.inbox(name)[before:]

    def buttons(self, name: str) -> list[str]:
        """Those on the last message that has some."""
        return next(
            (list(m.buttons) for m in reversed(self.chat.messages(self.member(name))) if m.buttons),
            [],
        )

    async def tap(self, name: str, label: str) -> list[str]:
        before, member = len(self.inbox(name)), self.member(name)
        for message in reversed(self.chat.messages(member)):
            for index, button in enumerate(message.buttons):
                if button == label:
                    await self.chat.press(member, message.id, index, wait=True)
                    await self.app.outbox.flush()
                    return self.inbox(name)[before:]
        raise AssertionError(f"{name} has no button {label!r}")

    async def advance(self, *, hours: float = 0, minutes: float = 0) -> None:
        clock.advance(timedelta(hours=hours, minutes=minutes))
        await self.app.outbox.flush()

    async def at(self, moment: datetime) -> None:
        clock.advance(moment - clock.now())
        await self.app.outbox.flush()

    async def run_periodic(self, name: str) -> object:
        return await next(t for t in self.app.periodic if t.name == name).run()

    async def task(self, name: str, title: str, due: date | None = None, **more: object) -> Task:
        member = self.member(name)
        due = due or START.date()
        made = {"assignee": member, "nudge": False, **more}
        return await self.board.create(member, title, "errand", 1, due, **made)  # type: ignore[arg-type]

    async def burnt_out(self, name: str) -> list[str]:
        self.primary.queue_tool_call("start_burnout", {})
        self.primary.queue_text("")
        return await self.say(name, "Can you put me in burnout mode?")

    # ----- pages --------------------------------------------------------------------------------

    async def page(self, name: str, path: str) -> str:
        return (await self._open(name, [(path, None)]))[0]

    async def post(self, name: str, path: str, /, **form: str) -> str:
        """Send a form as them: the page it leads to, with what it says there."""
        return (await self._open(name, [(path, form)]))[0]

    async def _open(self, name: str, steps: Sequence[tuple[str, dict | None]]) -> list[str]:
        pages = []
        async with web_client(SimpleNamespace(app=self.app)) as site:  # type: ignore[arg-type]
            token = WebAuth(self.store).create_link_token(self.member(name))
            assert (await site.post(f"/login/{token}")).status_code == 303
            csrf = csrf_of((await site.get("/")).text)
            for path, form in steps:
                if form is None:
                    answer = await site.get(path)
                else:
                    sent = await site.post(path, data={"csrf": csrf, **form})
                    assert sent.status_code == 303, (sent.status_code, sent.text[:300])
                    answer = await site.get(sent.headers["location"])
                assert answer.status_code == 200, (path, answer.status_code)
                pages.append(answer.text)
        return pages

    async def wall(self) -> str:
        """The wall's screen, on a frame its first adult paired."""
        async with web_client(SimpleNamespace(app=self.app)) as site:  # type: ignore[arg-type]
            code = self.app.services.get(WallDevices).new_code(self.store.list_members()[0])
            paired = await site.post("/wall/pair", data={"code": code})
            site.cookies.set(WALL_COOKIE, paired.cookies[WALL_COOKIE])
            page = await site.get("/wall")
            assert page.status_code == 200
            return page.text


@pytest.fixture
def solo() -> House:
    house = House("Ash's home", "Ash")
    house.store.create_child(house.member("Ash"), "Robin", BORN, pronouns="they")
    return house


@pytest.fixture
def triad() -> House:
    house = House("The Maple Street house", "Ada", "Bea", "Cal")
    house.partners("Ada", "Bea", "Cal")
    house.store.create_child(
        house.member("Ada"), "Theo", BORN, pronouns="he", guardians=adults(house.store)
    )
    return house


@pytest.fixture
def lodgers() -> House:
    house = House("Number 9", "Dana", "Eli", "Finn")
    house.partners("Dana", "Eli")
    return house


@pytest.fixture
def two_homes() -> tuple[House, House]:
    """Gale's home, and Hana's: two Themis that know nothing of each other."""
    homes = House("Gale's", "Gale"), House("Hana's", "Hana")
    for home in homes:
        home.store.create_child(home.store.list_members()[0], "Ivo", BORN)
    return homes


class Between:
    """HH15: what's between the two homes: each one's messages go to the other's web address.
    `down` cuts it; `sent` is everything that crossed, both ways."""

    def __init__(self, *homes: House) -> None:
        self.homes = {f"https://{h.store.list_members()[0].name.lower()}.example": h for h in homes}
        self.down = False
        self.sent: list[dict] = []
        for url, home in self.homes.items():
            home.app.services.site_url = url
            links_of(home).send = self.send

    async def send(self, url: str, body: dict, wait: float) -> dict:
        if self.down or url not in self.homes:
            raise Unreachable("The other home's Themi can't be reached.")
        async with web_client(SimpleNamespace(app=self.homes[url].app)) as site:  # type: ignore[arg-type]
            answer = (await site.post(PATH, json=body)).json()
        self.sent += [body, answer]
        return answer


def links_of(home: House) -> TwoHomes:
    return home.app.services.get(home_keys.two_homes)


@pytest.fixture
def apart() -> tuple[House, House, Between]:
    """`two_homes`, each with the Two homes module: able to link, and not linked yet."""
    homes = (
        House("Gale's", "Gale", more=[TwoHomesModule()]),
        House("Hana's", "Hana", more=[TwoHomesModule()]),
    )
    for home in homes:
        home.store.create_child(home.store.list_members()[0], "Ivo", BORN, pronouns="he")
    return *homes, Between(*homes)


async def link(gale: House, hana: House) -> None:
    """Ivo, linked: Gale shows a code, Hana enters it, and both say yes."""
    code = links_of(gale).new_code(gale.member("Gale"), gale.child("Ivo").id)
    made = await links_of(hana).enter(
        hana.member("Hana"), hana.child("Ivo").id, "https://gale.example", code
    )
    await links_of(hana).same_child(hana.member("Hana"), made.id, True)
    await gale.app.outbox.flush()
    await gale.tap("Gale", "Yes, the same")
    await hana.app.outbox.flush()
