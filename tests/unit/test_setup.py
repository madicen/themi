from collections.abc import Iterator

import pytest

from themi.accounts import AccountsError, AccountStore, InvalidValue, Role
from themi.accounts.setup import (
    pairing_instructions,
    parse_money_to_cents,
    run_init,
    run_invite,
    start_link,
)
from themi_home.spending import SpendingSettings

LONDON = ["Household", "UTC", "United Kingdom", "116 123", "no", "", "999", "0", "Erin"]


def make_io(answers: list[str]):
    asked: list[str] = []
    said: list[str] = []
    feed: Iterator[str] = iter(answers)

    def ask(question: str, default: str | None) -> str:
        asked.append(question)
        return next(feed)

    return ask, said.append, asked, said


@pytest.mark.parametrize(
    ("text", "cents"), [("200", 200_00), ("$150.50", 150_50), ("1,250", 1250_00), ("", 0)]
)
def test_parse_money(text: str, cents: int) -> None:
    assert parse_money_to_cents(text) == cents


@pytest.mark.parametrize("text", ["lots", "-5"])
def test_parse_money_rejects_nonsense(text: str) -> None:
    with pytest.raises(InvalidValue):
        parse_money_to_cents(text)


def test_init_creates_family_admin_and_invite(store: AccountStore) -> None:
    ask, say, _asked, said = make_io(
        ["The Household", "America/Los_Angeles", "us", "988", "yes", "", "911", "$200", "Erin"]
    )
    admin, code = run_init(store, ask, say)
    family = store.get_family()
    assert family is not None
    assert (family.name, family.timezone) == ("The Household", "America/Los_Angeles")
    assert store.household(SpendingSettings).takeout_budget_cents == 200_00  # CR7c
    assert admin.name == "Erin" and admin.role is Role.ADMIN
    assert any(f"/start {code}" in line for line in said)
    assert store.redeem_invite(code, 1001).id == admin.id


def test_init_re_asks_until_answers_are_valid(store: AccountStore) -> None:
    family = ["", "Household", "Nowhere/Land", "UTC", "Narnia", "other"]
    numbers = ["", "no", "", "", "112"]
    ask, say, asked, said = make_io([*family, *numbers, "lots", "50", "Erin"])
    run_init(store, ask, say)
    assert asked.count("Family name") == 2
    assert asked.count("Timezone, like Europe/London") == 2
    assert asked.count("Emergency number") == 2  # never one that wasn't given
    assert any("isn't a timezone" in line for line in said)
    assert store.get_family().timezone == "UTC"  # type: ignore[union-attr]


def test_init_refuses_when_family_exists(store: AccountStore) -> None:
    ask, say, *_ = make_io(LONDON)
    run_init(store, ask, say)
    with pytest.raises(AccountsError, match="already has a family"):
        run_init(store, ask, say)


def test_cancelled_init_saves_nothing(store: AccountStore) -> None:
    def ask(question: str, default: str | None) -> str:
        if question.startswith("Your first name"):
            raise EOFError
        answers = {"Family": "Household", "Timezone,": "UTC", "Country": "other", "Monthly": "0"}
        return answers.get(question.split()[0], "112")

    with pytest.raises(EOFError):
        run_init(store, ask, lambda _: None)
    assert store.get_family() is None


def test_invite_new_and_unpaired_members(store: AccountStore) -> None:
    ask, say, *_ = make_io(LONDON)
    run_init(store, ask, say)
    husband, first_code = run_invite(store, "Husband")
    assert husband.role is Role.MEMBER
    again, second_code = run_invite(store, "husband")
    assert again.id == husband.id and second_code != first_code
    store.redeem_invite(second_code, 1002)
    with pytest.raises(AccountsError, match="already paired"):
        run_invite(store, "Husband")
    helper, _ = run_invite(store, "Helper", Role.ADMIN)
    assert helper.is_admin


def test_pairing_instructions_add_a_tap_to_start_link_when_the_bot_is_known(
    store: AccountStore,
) -> None:
    _, code = run_init(store, *make_io(LONDON)[:2])
    erin = store.member_by_name("Erin")
    assert erin is not None
    plain = pairing_instructions(erin, code)
    assert f"/start {code}" in plain and "t.me" not in plain

    linked = pairing_instructions(erin, code, "themi_ai_bot")
    assert f"https://t.me/themi_ai_bot?start={code}" in linked
    assert f"/start {code}" in linked  # typing it still works

    web = pairing_instructions(erin, code, site="https://themi.example")  # HH10
    assert f"https://themi.example/join/{code}" in web and "Or open the Themi bot" in web


def test_start_link_shape() -> None:
    assert start_link("themi_ai_bot", "HA99-GJ6N") == "https://t.me/themi_ai_bot?start=HA99-GJ6N"
    assert start_link("@themi_ai_bot", "HA99-GJ6N") == "https://t.me/themi_ai_bot?start=HA99-GJ6N"


def test_init_shows_the_link_too(store: AccountStore) -> None:
    ask, say, _asked, said = make_io(LONDON)
    _, code = run_init(store, ask, say, bot_username="themi_ai_bot")
    assert any(f"https://t.me/themi_ai_bot?start={code}" in line for line in said)
