"""F103g (Erin's bug #356): a card that asks "which one?" can be answered in words.

"Laundry soap: which list?" had its buttons in Telegram, and the answer was typed on the
wall: "Things to buy". That went to the model as a new message, and the list was read back.
Now a message that only names one of the waiting card's buttons is that tap: the same
handler, no model call. Anything else goes to the model as before.

A module says which of its button kinds ask such a question in `services.choice_cards`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import timedelta
from typing import TYPE_CHECKING

from themi import clock
from themi.channels import buttons
from themi.channels.events import ButtonPress, InboundEvent
from themi.core.wording import STOPWORDS, name_key, same_word

if TYPE_CHECKING:
    from themi.accounts import Member
    from themi.core.services import Services

ANSWER_WITHIN = timedelta(minutes=10)  # later than this, the words are about something else
NOT_NOW = "Not now"  # the last button of such a card: none of them
NONE_WORDS = frozenset({"not now", "no", "neither", "none", "none of them", "never mind", "later"})
ORDINALS = {"first": 0, "second": 1, "third": 2, "last": -1}
EXTRA = STOPWORDS | {"one", "list", "that", "please", "put", "it", "add", "before", "in"}
STEM = 6  # "groceries" for "Grocery list"


def waiting(services: Services, member: Member) -> buttons.OpenCard | None:
    """The card they've just been asked on, if it's the last thing Themi said to them."""
    if not services.choice_cards:
        return None
    since = clock.now() - ANSWER_WITHIN
    card = buttons.open_card(
        services.store.db, member.id, sorted(services.choice_cards), since
    )  # fmt: skip
    if card is None:
        return None
    row = services.outbox.last(member_id=member.id, message_id=card.message_id)
    if row is None or services.outbox.replied_since(member.id, row["id"], besides="slow_notice"):
        return None
    return card


def _alike(a: str, b: str) -> bool:
    return same_word(a, b) or (len(a) >= STEM and a[:STEM] == b[:STEM])


def chosen(text: str, labels: Sequence[str]) -> int | None:
    """Which label these words pick, and only these words; None when they say more, or could
    mean two."""
    said = name_key(re.sub(r"[.!?,]+", " ", text))
    if said in NONE_WORDS:
        return labels.index(NOT_NOW) if NOT_NOW in labels else None
    real = [i for i, label in enumerate(labels) if label != NOT_NOW]
    same = [i for i in real if name_key(labels[i]) == said]
    if len(same) == 1:
        return same[0]
    words = [w for w in said.split() if w not in EXTRA]
    if len(words) == 1 and words[0] in ORDINALS:
        at = ORDINALS[words[0]]
        return real[at] if at < len(real) else None
    if not words:
        return None
    have = {i: name_key(labels[i]).split() for i in real}
    fits = [i for i in real if all(any(_alike(w, h) for h in have[i]) for w in words)]
    return fits[0] if len(fits) == 1 else None


def press(
    services: Services, member: Member, token: str, *, from_page: bool = False
) -> InboundEvent | None:
    """The tap on that button, as it would come from the chat; None when it's been answered
    already, or isn't a card that can be answered here."""
    tap = buttons.claim(services.store.db, token, member)
    if isinstance(tap, str):
        return None
    return InboundEvent(
        "button", member, member.telegram_user_id or 0, tap.message_id, clock.now(), 0,
        button=ButtonPress(tap.label, tap.kind, tap.payload, tap.message_id),
        from_page=from_page,
    )  # fmt: skip


def answer(services: Services, member: Member, text: str) -> InboundEvent | None:
    """The tap their words stand for, or None."""
    card = waiting(services, member)
    if card is None:
        return None
    which = chosen(text, [label for _, label in card.choices])
    return None if which is None else press(services, member, card.choices[which][0])
