"""KT1 (Children: Tween Plan): who may see a thing a child made.

Every row a child makes carries `privacy_scope`: "just me", "me and my parents" or "the
family". Each read path says who is looking (`HER`, `PARENTS`, or `EVERYONE` at the family's
wall) and keeps to `shown_to`. "Just me" means her parents don't see the item, a count of
them, or that any exist.
"""

from __future__ import annotations

JUST_ME, WITH_PARENTS, FAMILY = "just_me", "me_and_parents", "family"
SCOPES = (JUST_ME, WITH_PARENTS, FAMILY)
HER, PARENTS, EVERYONE = "her", "parents", "family"


def sees(audience: str, scope: str) -> bool:
    """Whether `audience` may see a thing kept with `scope`."""
    if audience == HER:
        return True
    if audience == PARENTS:
        return scope in (WITH_PARENTS, FAMILY)
    return scope == FAMILY


def shown_to(audience: str) -> tuple[str, ...]:
    """The scopes `audience` sees."""
    return tuple(s for s in SCOPES if sees(audience, s))


def scope_sql(audience: str) -> str:
    """`privacy_scope IN (...)` for a query: the scopes are fixed words, never input."""
    return "privacy_scope IN (" + ", ".join(f"'{s}'" for s in shown_to(audience)) + ")"
