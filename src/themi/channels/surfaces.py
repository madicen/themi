"""CH1, CH2: where a person talks with Themi: Telegram, Slack, Discord, the website's chat, the
wall.

Each is a channel (`ChannelSet`), called a surface where it matters which one. Two rules are
kept here:

- A message's number says which surface it's on. Telegram numbers its own; every other surface
  has a band of its own (`first_number`), so no two surfaces share a number and an edit always
  finds its message, wherever the person has written since.
- An answer goes back where it was asked. While something a person said is handled, `answering`
  holds who and where (as `family_group.group_replies` does), in every task that starts from
  it. What Themi starts itself goes to the person's own surface (`ChannelSet.own_surface`).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

BAND = 1_000_000_000  # how many messages a surface's band has room for
SLACK_FIRST = 5 * BAND
DISCORD_FIRST = 6 * BAND
WEB_FIRST = 10 * BAND
WALL_FIRST = 20 * BAND

# CH3: whether the message being sent now must stay off a screen others can see, though it
# answers something said there (Santa's side).
own_screen_only: ContextVar[bool] = ContextVar("own_screen_only", default=False)

# (member id, surface) while what they said there is handled.
answering: ContextVar[tuple[int, str] | None] = ContextVar("answering", default=None)


@contextmanager
def answers_on(member_id: int, surface: str | None) -> Iterator[None]:
    """What's sent to them in this block goes to `surface` (None: their own)."""
    token = answering.set((member_id, surface) if surface else None)
    try:
        yield
    finally:
        answering.reset(token)


def answering_on(member_id: int) -> str | None:
    """The surface this person is being answered on right now, if they are."""
    now = answering.get()
    return now[1] if now is not None and now[0] == member_id else None


def on_a_shared_screen(message_id: int | None) -> bool:
    """CH3: a message on the wall, which guests can see."""
    return message_id is not None and message_id >= WALL_FIRST


def on_a_page(message_id: int | None) -> bool:
    """A message on one of Themi's own pages, which nobody's phone tells them about: it's
    seen when the page is opened (CH2)."""
    return message_id is not None and message_id >= WEB_FIRST
