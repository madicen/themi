"""IN20b4: who can see a channel, by Discord's rules."""

from __future__ import annotations

from typing import Any

import pytest

from themi.channels.discord_group import ADMINISTRATOR, SEE, can_see

SERVER, PARENTS, BOSSES, ERIN = "1", "2", "3", "10"
GUILD = {
    "id": SERVER,
    "owner_id": "99",
    "roles": [
        {"id": SERVER, "permissions": str(SEE)},
        {"id": PARENTS, "permissions": "0"},
        {"id": BOSSES, "permissions": str(ADMINISTRATOR)},
    ],
}


def rule(who: str, *, allow: int = 0, deny: int = 0) -> dict[str, Any]:
    return {"id": who, "allow": str(allow), "deny": str(deny)}


@pytest.mark.parametrize(
    ("rules", "roles", "sees"),
    [
        ([], [], True),
        ([rule(SERVER, deny=SEE)], [], False),
        ([rule(SERVER, deny=SEE), rule(PARENTS, allow=SEE)], [PARENTS], True),
        ([rule(SERVER, deny=SEE), rule(PARENTS, allow=SEE)], [], False),
        ([rule(SERVER, deny=SEE), rule(ERIN, allow=SEE)], [], True),
        ([rule(PARENTS, allow=SEE), rule(ERIN, deny=SEE)], [PARENTS], False),
        ([rule(SERVER, deny=SEE)], [BOSSES], True),
    ],
)
def test_who_sees_a_channel(rules: list[dict[str, Any]], roles: list[str], sees: bool) -> None:
    channel = {"id": "5", "permission_overwrites": rules}
    assert can_see(GUILD, channel, {"roles": roles}, ERIN) is sees


def test_the_owner_sees_everything() -> None:
    channel = {"id": "5", "permission_overwrites": [rule(SERVER, deny=SEE)]}
    assert can_see(GUILD, channel, {"roles": []}, "99")
