"""A message as Themi reads it, whichever service it came from (IN3a), and the reading that
every service's mail needs: HTML to text, which of two bodies the reader saw, and tracking
numbers.

- Body: the text/plain part; failing that, the text/html part with tags, scripts and styles
  stripped. Capped at `MAX_BODY` characters. When the HTML has more of the service's own
  snippet in it than the plain part, the HTML is the text: it's what the reader saw (bug
  #134: SoFi's plain part was another template's, "You've cancelled").
- Tracking numbers (PT1): searched for in the whole text, before the cap, and in the HTML's
  link addresses (`themi.mail.tracking`). Only the numbers are kept, never the links.

Everything here is external text. It's stored and later shown to models only inside a data
block (see themi.core.prompts).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from html.parser import HTMLParser

from themi.mail.tracking import Found, find

MAX_BODY = 20_000


@dataclass(frozen=True)
class Attachment:
    filename: str
    mime_type: str
    size: int


@dataclass(frozen=True)
class Message:
    id: str  # the service's own
    thread_id: str
    from_address: str
    from_name: str
    to: tuple[str, ...]
    subject: str
    snippet: str
    text: str
    attachments: tuple[Attachment, ...]
    received_at: datetime
    message_id_header: str = ""
    tracking: tuple[Found, ...] = ()  # PT1
    in_inbox: bool = True
    unread: bool = True
    tab: str = ""  # the inbox tab it's in; empty for the main inbox
    web_link: str = ""  # where it opens, from a service that says (IN11b)
    labels: tuple[str, ...] = ()  # as a service with labels gave them, for that service only


class _TextOnly(HTMLParser):
    BLOCKS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "section"})
    SKIP = frozenset({"script", "style", "head", "title"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.links: list[str] = []  # PT1: hrefs, searched for tracking numbers
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)
        if tag in self.SKIP:
            self._skipping += 1
        elif tag in self.BLOCKS:
            self.out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skipping:
            self._skipping -= 1
        elif tag in self.BLOCKS:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.out.append(data)


def html_to_text(html: str) -> str:
    parser = _TextOnly()
    parser.feed(html)
    parser.close()
    return tidy("".join(parser.out))


def html_links(html: str) -> list[str]:
    """PT1: the HTML's link addresses, in order."""
    parser = _TextOnly()
    parser.feed(html)
    parser.close()
    return parser.links


def tidy(text: str) -> str:
    lines = [re.sub("[ \t\u00a0]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _snippet_words(snippet: str, text: str) -> int:
    """How many of the snippet's first eight words (of four letters or more) are in the
    text. On the real email of bug #134: the plain part 2 of 4, the HTML 4."""
    words = re.findall(r"[a-z0-9$]{4,}", unescape(snippet).lower())[:8]
    have = set(re.findall(r"[a-z0-9$]{4,}", text.lower()))
    return sum(w in have for w in words)


def readable(
    plain: str, html: str, snippet: str = "", sender: str = ""
) -> tuple[str, tuple[Found, ...]]:
    """What a message's two bodies say, as (its text, capped; its tracking numbers)."""
    text = tidy(plain) if plain.strip() else html_to_text(html)
    if plain.strip() and html:
        from_html = html_to_text(html)
        if _snippet_words(snippet, from_html) > _snippet_words(snippet, text):
            text = from_html
    links = html_links(html) if html else []
    return text[:MAX_BODY], tuple(find(text, links, sender))
