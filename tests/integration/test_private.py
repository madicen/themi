"""TP3: with Private on, only an AI at home answers, and nothing gets past the guard."""

from __future__ import annotations

import asyncio
import logging
import socket
from collections.abc import Iterator
from types import SimpleNamespace

import httpx
import openai
import pytest

from tests.fakes.http_ai import FakeAIServer, openai_completion
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import csrf_of, sign_in, web_client
from tests.scenarios.harness import ModelBank
from themi import cli
from themi.accounts import Member
from themi.ai.router import AIRouter, AllProvidersFailed
from themi.ai.settings import AISettingsStore, AITask, RouteEntry
from themi.ai.types import Message
from themi.app import App, build_app
from themi.backup import BackupConfig, Backups, S3Config
from themi.backup.job import BackupJob
from themi.migration.pairing import Pairing, PairingError
from themi.modules import StartReport
from themi.outside import Guard, Home, KeptHome, guard, home_address, home_name
from themi.standard.web_chat import WebChatModule
from themi.storage.secrets import Secret

OUTSIDE = "203.0.113.7"  # documentation's own range: nobody's


@pytest.fixture
def guarded() -> Iterator[Guard]:
    guard.start()
    yield guard
    guard.stop()


# ----- what's at home ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1", "10.0.0.4", "172.20.1.1", "192.168.1.20", "169.254.3.3", "100.100.1.2",
     "::1", "fe80::1%eth0", "fd12::9", "::ffff:192.168.1.2", "0.0.0.0"],
)  # fmt: skip
def test_addresses_at_home(host: str) -> None:
    assert home_address(host) is True


@pytest.mark.parametrize(
    "host",
    ["8.8.8.8", OUTSIDE, "172.32.0.1", "100.128.0.1", "2001:4860:4860::8888", "::ffff:8.8.8.8"],
)
def test_addresses_outside(host: str) -> None:
    assert home_address(host) is False


def test_names() -> None:
    for name in ("localhost", "ollama", "nas.local", "pi.tail1234.ts.net", "ai.home.arpa"):
        assert home_name(name), name
    for name in ("api.openai.com", "example.org", "evil.local.example.com"):
        assert not home_name(name), name


async def test_a_name_that_might_be_at_home_is_looked_up_once() -> None:
    asked: list[str] = []
    points = {"ai.example.org": ["192.168.1.9"], "both.example.org": ["10.0.0.1", "8.8.8.8"]}

    def lookup(host: str) -> list[str]:
        asked.append(host)
        return points[host]

    home = Home(lookup)
    assert home.is_home("https://ai.example.org/v1") is None
    assert await home.check("https://ai.example.org/v1")
    assert await home.check("https://ai.example.org:8443/other")
    assert not await home.check("http://both.example.org")  # any address outside is outside
    assert asked == ["ai.example.org", "both.example.org"]
    guard.names.clear()


async def test_a_lookup_that_fails_is_tried_again() -> None:
    answers: list[list[str] | None] = [None, ["10.0.0.2"]]

    def lookup(host: str) -> list[str]:
        answer = answers.pop(0)
        if answer is None:
            raise socket.gaierror("try later")
        return answer

    home = Home(lookup)
    assert not await home.check("http://ai.example.org")
    assert await home.check("http://ai.example.org")
    guard.names.clear()


# ----- the guard --------------------------------------------------------------------------


async def test_the_guard_stops_every_way_out(
    guarded: Guard, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, "themi.outside")
    with pytest.raises(KeptHome):
        socket.create_connection((OUTSIDE, 443), timeout=1)
    with pytest.raises(KeptHome):
        socket.getaddrinfo("example.org", 443)
    with pytest.raises(KeptHome), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.sendto(b"x", (OUTSIDE, 53))
    with pytest.raises(OSError):
        await asyncio.open_connection(OUTSIDE, 443)
    with pytest.raises(OSError):
        await asyncio.get_running_loop().getaddrinfo("example.org", 443)
    async with httpx.AsyncClient() as client:
        with pytest.raises(httpx.ConnectError):
            await client.get("https://example.org/")
    with pytest.raises(httpx.ConnectError):
        httpx.get(f"http://{OUTSIDE}/")
    async with openai.AsyncOpenAI(api_key="x", base_url="https://example.org/v1",
                                  max_retries=0) as sdk:  # fmt: skip
        with pytest.raises(openai.APIConnectionError):
            await sdk.models.list()
    said = [r.getMessage() for r in caplog.records]
    assert any("from contacting example.org" in line for line in said)
    assert len(said) == len(set(said))  # once each, however often it's tried


async def test_home_still_answers_with_the_guard_on(guarded: Guard, fake_ai: FakeAIServer) -> None:
    fake_ai.reset()
    fake_ai.queue(openai_completion("Hello"))
    async with httpx.AsyncClient() as client:
        assert (await client.post(f"{fake_ai.url}/v1/chat/completions")).status_code == 200


async def test_a_name_that_moves_outside_is_stopped_as_it_connects(guarded: Guard) -> None:
    home = Home(lambda _host: ["192.168.1.9"])
    assert await home.check("http://ai.example.org")
    guarded._name("ai.example.org")  # its lookup may go on
    with pytest.raises(KeptHome):  # but where it leads now is checked too
        guarded._address("8.8.8.8")


def test_the_guard_does_nothing_until_private_is_on() -> None:
    quiet = Guard()
    quiet._hook("socket.connect", (None, (OUTSIDE, 443)))
    quiet.on = True
    with pytest.raises(KeptHome):
        quiet._hook("socket.connect", (None, (OUTSIDE, 443)))
    quiet._hook("socket.connect", (None, "/run/a.sock"))  # a socket file is this machine


# ----- the AI -----------------------------------------------------------------------------


def private_app(family: SeededFamily, models: ModelBank) -> App:
    modules = [m for m in family_modules() if m.name in ("tasks", "voice_notes", "pictures")]
    return build_app(
        family.db, family.store.cipher, None, provider_factory=models,
        modules=[*modules, WebChatModule()], report=StartReport(private=True),
    )  # fmt: skip


async def ask(router: AIRouter, member: Member) -> str:
    client = router.client_for(member.id, AITask.CONVERSATION)
    return (await client.chat("Be brief.", [Message.user("hi")])).text


async def test_a_fallback_outside_is_never_used(family: SeededFamily) -> None:
    models = ModelBank()
    app = private_app(family, models)
    ai, erin = app.ai_settings, family.erin
    home = ai.add_backend(erin, erin.id, "Mine", "ollama", model="mine")
    claude = ai.add_backend(erin, erin.id, "Claude", "anthropic", model="cloud",
                            api_key=Secret("sk-x"))  # fmt: skip
    router = ai.add_backend(erin, erin.id, "Router", "openai_compat", model="router",
                            base_url=f"http://{OUTSIDE}/v1")  # fmt: skip
    chain = [RouteEntry(claude.id), RouteEntry(router.id), RouteEntry(home.id)]
    ai.set_chain(erin, erin.id, AITask.CONVERSATION, chain)
    models["mine"].queue_text("From home")
    assert await ask(app.router, erin) == "From home"
    assert not models["cloud"].requests and not models["router"].requests
    assert ai.chain(erin.id, AITask.CONVERSATION) == chain  # kept, for when it's lifted
    assert ai.get_backend(claude.id).has_key
    ai.remove_backend(erin, home.id)
    with pytest.raises(AllProvidersFailed) as failed:
        await ask(app.router, erin)
    assert failed.value.needs_setup and not models["cloud"].requests


async def test_the_admins_server_answers_who_has_none(family: SeededFamily) -> None:
    models = ModelBank()
    app = private_app(family, models)
    ai, erin, husband = app.ai_settings, family.erin, family.husband
    admin, other = (erin, husband) if erin.is_admin else (husband, erin)
    ai.add_backend(admin, admin.id, "Keyed", "openai_compat", model="keyed",
                   base_url="http://nas.local/v1", api_key=Secret("theirs"))  # fmt: skip
    ai.add_backend(admin, admin.id, "The PC", "ollama", model="pc")
    models["pc"].queue_text("Hello from the PC")
    assert await ask(app.router, other) == "Hello from the PC"
    assert not models["keyed"].requests  # an admin's key is theirs alone
    assert ai.backends(other.id) == []  # no Gemini made for them


async def test_voice_and_pictures_need_a_model_that_can(family: SeededFamily) -> None:
    app = private_app(family, ModelBank())
    ai, erin = app.ai_settings, family.erin
    ai.add_backend(erin, erin.id, "Plain", "ollama", model="plain")
    assert not await app.router.can_hear(erin.id)
    assert not await app.router.can_see(erin.id)
    ai.add_backend(erin, erin.id, "Able", "ollama", model="able",
                   supports_audio=True, supports_images=True)  # fmt: skip
    assert await app.router.can_hear(erin.id)
    assert await app.router.can_see(erin.id)


async def test_without_private_nothing_is_asked(family: SeededFamily) -> None:
    router = AIRouter(AISettingsStore(family.db, family.store.cipher))
    assert router.home is None
    assert await router.can_hear(family.erin.id) and await router.can_see(family.erin.id)


# ----- the pages --------------------------------------------------------------------------


async def test_my_ai_takes_only_a_server_at_home(family: SeededFamily) -> None:
    app = private_app(family, ModelBank())
    scenario = SimpleNamespace(app=app, member=app.store.member_by_name)
    async with web_client(scenario) as site:  # type: ignore[arg-type]
        await sign_in(scenario, site, "Erin")  # type: ignore[arg-type]
        page = await site.get("/ai")
        assert "Private is on, so only an AI at home answers" in page.text
        csrf = csrf_of(page.text)
        form = {"csrf": csrf, "label": "Cloud", "kind": "openai_compat"}
        refused = await site.post("/ai/backends", data={**form, "base_url": f"http://{OUTSIDE}/v1"})
        assert refused.status_code == 400 and "the AI has to be at home" in refused.text
        taken = await site.post(
            "/ai/backends", data={**form, "label": "PC", "base_url": "http://192.168.1.20:11434/v1"}
        )
        assert taken.status_code == 303
        assert [b.label for b in app.ai_settings.backends(family.erin.id)] == ["PC"]


async def test_no_page_loads_anything_from_outside(family: SeededFamily) -> None:
    from fastapi import Response

    from themi.web.site import security_headers

    for page in ("picker", "session", ""):
        response = Response(headers={"X-Themi-Page": page} if page else None)
        security_headers(response, private=True)
        assert "https://" not in response.headers["Content-Security-Policy"], page
    picker = Response(headers={"X-Themi-Page": "picker"})
    security_headers(picker)
    assert "https://apis.google.com" in picker.headers["Content-Security-Policy"]


# ----- the core's own ---------------------------------------------------------------------


async def test_a_backup_outside_doesnt_run_and_says_so_once(family: SeededFamily) -> None:
    sent: list[str] = []

    class Outbox:
        async def send(self, member: Member, text: str, **kwargs: object) -> None:
            assert member.is_admin
            sent.append(str(kwargs["dedupe_key"]))

    config = BackupConfig(S3Config(f"https://{OUTSIDE}", "b", "k", Secret("s")))
    backups = Backups(config, family.store.cipher)
    job = BackupJob(family.store, backups, Outbox(), home=Home())  # type: ignore[arg-type]
    assert await job.run() == "kept home"
    assert sent and len(set(sent)) == 1
    assert family.db.scalar("SELECT COUNT(*) FROM backup_runs") == 0


async def test_pairing_with_a_themi_outside(family: SeededFamily) -> None:
    pairing = Pairing(family.db, family.store.cipher, "Ours", "http://t", home=Home())
    admin = next(m for m in (family.erin, family.husband) if m.is_admin)

    async def never(url: str, body: dict[str, object]) -> dict[str, object]:
        raise AssertionError("sent")

    with pytest.raises(PairingError, match="Private is on"):
        await pairing.pair(admin, f"https://{OUTSIDE}", "ABCD", never)


def test_every_command_is_guarded(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "themi.toml").write_text("[core]\nprivate = true\n")
    monkeypatch.setenv("THEMI_CONFIG", str(tmp_path / "themi.toml"))
    try:
        assert cli.main(["keygen"]) == 0 and not guard.on
        assert cli._keep_home() and guard.on
    finally:
        guard.stop()
