"""IN11a, IN11b: signing in at Microsoft, and what its services need besides what every mail
service must do (`test_mail_services.py`)."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from tests.fakes.microsoft import CLIENT_SECRET, REDIRECT_URI, FakeMicrosoft
from tests.fixtures.family import SeededFamily
from tests.fixtures.mail_service import raw_message
from themi import clock
from themi.accounts import LinkedAccount, Member
from themi.mail import AccessLost, NotAnswering
from themi.modules.settings import SettingsProblem, read_settings
from themi_microsoft.graph import Graph, GraphError
from themi_microsoft.outlook_mail import OutlookMail
from themi_microsoft.settings import MicrosoftSettings
from themi_microsoft.sign_in import MicrosoftAccounts, SignInError

ADDRESS = "erin@outlook.example"


@pytest.fixture
def accounts(family: SeededFamily, fake_microsoft: FakeMicrosoft) -> MicrosoftAccounts:
    clock.freeze(datetime(2026, 10, 21, 17, 0, tzinfo=UTC))
    accounts = MicrosoftAccounts(family.store, fake_microsoft.config())
    accounts.wanted.add("mail")
    return accounts


def came_back(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


async def sign_in(
    accounts: MicrosoftAccounts,
    fake: FakeMicrosoft,
    member: Member,
    address: str = ADDRESS,
    scopes: tuple[str, ...] | None = None,
) -> tuple[LinkedAccount, bool]:
    back = came_back(fake.consent(accounts.start_url(member, REDIRECT_URI), address, scopes))
    return await accounts.finish(member, back["state"], back["code"], REDIRECT_URI)


# ----- signing in ---------------------------------------------------------------------------


def test_microsoft_is_asked_for_what_the_modules_use_and_no_more(
    accounts: MicrosoftAccounts, family: SeededFamily
) -> None:
    asked = came_back(accounts.start_url(family.erin, REDIRECT_URI))
    assert asked["scope"].split() == ["offline_access", "User.Read", "Mail.ReadWrite"]
    assert "Send" not in asked["scope"] and CLIENT_SECRET not in str(asked)


async def test_a_new_account_is_used_for_nothing_until_they_say(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    account, new = await sign_in(accounts, fake_microsoft, family.erin)
    assert new and account.address == ADDRESS and account.uses == {"mail": False}
    kept = family.db.one("SELECT refresh_token FROM linked_accounts WHERE id = ?", (account.id,))
    assert kept is not None and b"refresh-" not in bytes(kept["refresh_token"])


async def test_signing_in_again_keeps_the_account_as_it_was(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    account, _ = await sign_in(accounts, fake_microsoft, family.erin)
    family.store.switch_account_use(family.erin, account.id, "mail", True)
    family.store.set_linked_account_enabled(account.id, False)
    again, new = await sign_in(accounts, fake_microsoft, family.erin)
    assert (again.id, again.enabled, again.uses, new) == (account.id, True, {"mail": True}, False)


async def test_a_sign_in_belongs_to_who_began_it(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    back = came_back(
        fake_microsoft.consent(accounts.start_url(family.husband, REDIRECT_URI), ADDRESS)
    )
    with pytest.raises(SignInError, match="someone else"):
        await accounts.finish(family.erin, back["state"], back["code"], REDIRECT_URI)
    with pytest.raises(SignInError, match="already used"):
        await accounts.finish(family.husband, back["state"], back["code"], REDIRECT_URI)
    assert family.store.linked_accounts(family.erin.id) == []


async def test_nothing_is_added_when_nothing_was_allowed(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    with pytest.raises(SignInError, match="nothing was added"):
        await sign_in(accounts, fake_microsoft, family.erin, scopes=("offline_access", "User.Read"))
    assert family.store.linked_accounts(family.erin.id) == []


async def test_an_account_someone_else_has_here_stays_theirs(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    await sign_in(accounts, fake_microsoft, family.erin)
    with pytest.raises(SignInError, match="someone else here"):
        await sign_in(accounts, fake_microsoft, family.husband)


# ----- staying signed in ----------------------------------------------------------------------


async def test_the_newest_refresh_token_is_the_one_kept(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    account, _ = await sign_in(accounts, fake_microsoft, family.erin)
    first = await accounts.access_token(account.id)
    for _ in range(3):  # each old one stops working in the fake
        clock.advance(timedelta(hours=2))
        assert await accounts.access_token(account.id) != first
    assert family.store.refresh_token(account.id).reveal() in fake_microsoft.state.refresh_tokens


async def test_two_at_once_refresh_it_once(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    account, _ = await sign_in(accounts, fake_microsoft, family.erin)
    clock.advance(timedelta(hours=2))
    asked = len(fake_microsoft.state.token_requests)
    both = await asyncio.gather(*(accounts.access_token(account.id) for _ in range(2)))
    assert both[0] == both[1] and len(fake_microsoft.state.token_requests) == asked + 1


async def test_an_access_token_refused_early_is_renewed(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    account, _ = await sign_in(accounts, fake_microsoft, family.erin)
    fake_microsoft.state.access_tokens.clear()
    assert (await OutlookMail(Graph(accounts)).mailbox(account).start()).recent == []


async def test_the_apps_own_secret_running_out_is_nobodys_account_lost(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    account, _ = await sign_in(accounts, fake_microsoft, family.erin)
    box = OutlookMail(Graph(accounts)).mailbox(account)
    place = (await box.start()).place
    clock.advance(timedelta(hours=2))
    fake_microsoft.state.secret_over = True
    with pytest.raises(NotAnswering):
        await box.changes(place)
    assert accounts.app_refused
    fake_microsoft.state.secret_over = False
    await box.changes(place)
    assert not accounts.app_refused
    clock.advance(timedelta(hours=2))
    fake_microsoft.take_back(ADDRESS)
    with pytest.raises(AccessLost):
        await box.changes(place)


async def test_the_token_goes_nowhere_but_microsoft(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    account, _ = await sign_in(accounts, fake_microsoft, family.erin)
    graph = Graph(accounts).of(account.id)
    for address in ("https://elsewhere.example/v1.0/me", f"{fake_microsoft.url}/v1.0.evil/me"):
        with pytest.raises(GraphError, match="isn't an address"):
            await graph.get(address)


# ----- the inbox --------------------------------------------------------------------------------


async def test_putting_away_leaves_what_its_owner_has_filed(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    account, _ = await sign_in(accounts, fake_microsoft, family.erin)
    kept = fake_microsoft.state.mail[ADDRESS]
    message = kept.deliver(raw_message("The bill"), clock.now(), "AQwork=")
    assert await OutlookMail(Graph(accounts)).mailbox(account).archive(message) == message
    assert kept.messages[message].folder == "AQwork="


async def test_old_mail_touched_again_isnt_new(
    accounts: MicrosoftAccounts, fake_microsoft: FakeMicrosoft, family: SeededFamily
) -> None:
    account, _ = await sign_in(accounts, fake_microsoft, family.erin)
    box = OutlookMail(Graph(accounts)).mailbox(account)
    kept = fake_microsoft.state.mail[ADDRESS]
    message = kept.deliver(raw_message("The bill"), clock.now())
    place = (await box.start()).place
    clock.advance(timedelta(days=8))
    kept.change(message, read=True)
    changes = await box.changes(place)
    assert changes.new == [] and changes.handled == [(message, "read")]


# ----- the settings -----------------------------------------------------------------------------


def read(**env: str) -> MicrosoftSettings:
    return read_settings(MicrosoftSettings, env, {}, "microsoft")


def test_the_settings_need_the_day_the_secret_ends() -> None:
    both = {"MICROSOFT_CLIENT_ID": "id", "MICROSOFT_CLIENT_SECRET": "secret"}
    assert read().config() is None
    with pytest.raises(SettingsProblem, match="the day the secret expires"):
        read(**both)
    with pytest.raises(SettingsProblem, match="year first"):
        read(**both, MICROSOFT_SECRET_ENDS="31/10/2028")
    said = read(**both, MICROSOFT_SECRET_ENDS="2028-10-31")
    config = said.config()
    assert said.ends == date(2028, 10, 31) and config is not None
    assert config.graph_url == "https://graph.microsoft.com/v1.0"
