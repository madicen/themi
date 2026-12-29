"""IN20b1, IN20b2: Themi's words and buttons as Discord takes them, with nothing sent anywhere.

- Text: Themi writes plain text, so what Discord would read as formatting is escaped (links
  are left whole). Up to 2,000 characters it's the message; up to 4,096 it's an embed; past
  that it's several messages.
- Buttons: rows as on Telegram; each button's `custom_id` is its callback token, and a link
  button opens its page.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from themi.channels.buttons import button_rows
from themi.channels.events import Button

CONTENT_LIMIT = 2000
EMBED_LIMIT = 4096
LABEL_LIMIT = 80
ROWS, PER_ROW = 5, 5
NO_PREVIEWS = 1 << 2  # SUPPRESS_EMBEDS

_URL = re.compile(r"https?://[^\s<>]+")
_MARKS = re.compile(r"[\\*_~`|<\[]")
_LINE_START = re.compile(r"^([ \t]*)(>|#|-|\+|\d+(?=[.)]))", re.MULTILINE)
_MENTION = re.compile(r"<(?:@[!&]?|#)\d+>")
_NAMED = re.compile(r"<a?(:\w+:)\d+>|</([^:>]+):\d+>")
_BRACKETED_URL = re.compile(r"<(https?://[^\s<>]+)>")


def escape(text: str) -> str:
    out, at = [], 0
    for url in _URL.finditer(text):
        out += [_marks(text[at : url.start()], at), url[0]]
        at = url.end()
    out.append(_marks(text[at:], at))
    return "".join(out)


def _marks(text: str, at: int) -> str:
    """`at`: where it starts in the whole; what follows a link isn't the start of a line."""
    text = _MARKS.sub(lambda m: f"\\{m[0]}", text)

    def line_start(m: re.Match[str]) -> str:
        if at and m.start() == 0:
            return m[0]
        return f"{m[1]}{m[2]}\\" if m[2].isdigit() else f"{m[1]}\\{m[2]}"

    return _LINE_START.sub(line_start, text)


def plain(text: str) -> str:
    """What someone wrote, as words: mentions out, an emoji or command by its name."""
    text = _MENTION.sub(" ", text)
    text = _NAMED.sub(lambda m: m[1] or f"/{m[2]}", text)
    text = _BRACKETED_URL.sub(r"\1", text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def parts(text: str) -> list[str]:
    """The text, escaped, in as many messages as it takes (nearly always one)."""
    escaped = escape(text) or "\u200b"
    if len(escaped) <= EMBED_LIMIT:
        return [escaped]
    out = []
    while len(escaped) > EMBED_LIMIT:
        cut = escaped.rfind("\n", 1, EMBED_LIMIT)
        if cut <= 0:
            cut = escaped.rfind(" ", 1, EMBED_LIMIT)
        if cut <= 0:
            cut = EMBED_LIMIT
            while escaped[cut - 1] == "\\":  # never between an escape and its character
                cut -= 1
        out.append(escaped[:cut])
        escaped = escaped[cut:].lstrip("\n ")
    return [*out, escaped] if escaped else out


def body(escaped: str, components: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """A message (or an edit, which replaces both kinds of text) with these words."""
    short = len(escaped) <= CONTENT_LIMIT
    return {
        "content": escaped if short else "",
        "embeds": [] if short else [{"description": escaped}],
        "components": components or [],
        "allowed_mentions": {"parse": []},  # no words of Themi's ping anyone
    }


def button_components(
    buttons: Sequence[Button], tokens: Sequence[str | None]
) -> list[dict[str, Any]]:
    """The buttons as rows. `tokens[i]` is button i's callback token, or None for a link."""
    rows = button_rows([b.label for b in buttons]) if buttons else []
    if len(rows) > ROWS:  # Discord has no room for more rows, but for more in each
        order = list(range(min(len(buttons), ROWS * PER_ROW)))
        rows = [order[i : i + PER_ROW] for i in range(0, len(order), PER_ROW)]
    out = []
    for row in rows:
        made = []
        for i in row:
            button, token = buttons[i], tokens[i]
            one: dict[str, Any] = {"type": 2, "label": button.label[:LABEL_LIMIT] or "\u200b"}
            one |= (
                {"style": 5, "url": button.link}
                if token is None
                else {"style": 2, "custom_id": token}
            )
            made.append(one)
        out.append({"type": 1, "components": made})
    return out


# What Themi's features look for, without the mark Discord adds to some emoji.
_BARE = {"✍️": "✍", "❤": "❤️"}


def emoji_for(name: str) -> str:
    return _BARE.get(name, name)
