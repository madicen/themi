"""IN20b4: who can see a channel of a Discord server, worked out as Discord does: the server's
owner and administrators always; else the roles' permissions, changed by the channel's own
rules for everyone, for their roles, and for them."""

from __future__ import annotations

from typing import Any

ADMINISTRATOR = 1 << 3
SEE = 1 << 10  # VIEW_CHANNEL


def can_see(
    guild: dict[str, Any], channel: dict[str, Any], person: dict[str, Any], user_id: str
) -> bool:
    if str(guild.get("owner_id")) == user_id:
        return True
    everyone = str(guild["id"])  # the role everyone has is numbered as the server
    theirs = {everyone, *(str(r) for r in person.get("roles") or [])}
    allowed = 0
    for role in guild.get("roles") or []:
        if str(role["id"]) in theirs:
            allowed |= int(role.get("permissions") or 0)
    if allowed & ADMINISTRATOR:
        return True
    rules = {str(r["id"]): r for r in channel.get("permission_overwrites") or []}
    for ids in ({everyone}, theirs - {everyone}, {user_id}):
        found = [rules[i] for i in ids if i in rules]
        for rule in found:
            allowed &= ~int(rule.get("deny") or 0)
        for rule in found:
            allowed |= int(rule.get("allow") or 0)
    return bool(allowed & SEE)
