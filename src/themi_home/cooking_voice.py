"""Push-to-talk on the cook screen (CK8).

A large mic button, only once the person has turned on
"Voice on the cook screen" in Settings (Chrome sends the audio to Google to recognise it, and
the setting says so). One phrase per press; no always-listening voice.

The words heard go to the same handlers as a typed line (RC3's): "next", "back", "repeat",
"go to step 4", "add two minutes", "how long left", "cancel the timer". Anything else goes to
Ask Themi, as a question typed in the drawer would. Telegram voice notes work as before.

AP6: a browser without speech recognition (the Themi app's WebView) records the phrase, and
`written_out` has it transcribed as a voice note is.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from themi import clock
from themi.accounts import Member
from themi.ai.settings import AITask
from themi.channels.events import InboundEvent
from themi.core.heard_names import as_this_household_says, names_to_hear

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi_home.cooking import Cooking, Session

NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "twenty": 20, "thirty": 30, "a": 1, "an": 1,
}  # fmt: skip
NUMBER_WORDS = re.compile(
    r"\b(" + "|".join(k for k in NUMBERS if len(k) > 2) + r"|an?(?= (?:more )?minutes?\b))\b"
)
MAX_HEARD = 200
MAX_CLIP = 2_000_000  # far more than the 15 s the screen records
MISSED = "Didn't catch that. Try again."

log = logging.getLogger(__name__)


def plain(heard: str) -> str:
    """The words as a typed line: lower case, no end punctuation, numbers as digits
    ("Add two minutes." is "add 2 minutes"; "go to step four" is "go to step 4")."""
    said = " ".join(heard.lower().replace("\u2019", "'").strip().rstrip("!?.").split())
    said = NUMBER_WORDS.sub(lambda m: str(NUMBERS[m.group(1)]), said)
    return re.sub(r"\b(\d+) more minutes?\b", r"\1 minutes", said)


@dataclass(frozen=True)
class Heard:
    words: str  # what was heard, shown briefly under the button
    said: str = ""  # an answer the screen shows ("4 min left on step 3.")
    ask: bool = False  # not a cooking phrase: it goes to Ask Themi


async def written_out(services: Services, member: Member, audio: bytes, mime_type: str) -> str:
    """AP6: a clip's words, or "" when nothing was heard."""
    if not audio or len(audio) > MAX_CLIP:
        return ""
    client = services.router.client_for(member.id, AITask.TRANSCRIPTION)
    try:
        heard = await client.transcribe(
            audio, mime_type.split(";")[0].strip() or "audio/webm",
            names=names_to_hear(services, member),
        )  # fmt: skip
    except Exception as exc:
        log.warning("A clip on the cook screen wasn't written out (%s)", type(exc).__name__)
        return ""
    return as_this_household_says(services, member, heard.text.strip())


async def say(cooking: Cooking, member: Member, session: Session, heard: str) -> Heard:
    """One phrase from the mic, into RC3's text handlers, else Ask Themi."""
    words = " ".join(heard.split())[:MAX_HEARD]
    phrase = plain(words)
    if not phrase:
        return Heard(words)
    event = InboundEvent(
        "text", member, member.telegram_user_id or 0, None, clock.now(), 0, text=phrase,
        in_group=session.in_group and session.member_id != member.id, from_page=True,
    )  # fmt: skip
    if cooking.notes is not None and await cooking.notes.on_said(
        session, member, words, how="voice", from_page=True
    ):  # CF2: "note: split this into two"
        return Heard(words, "Noted for after.")
    timers = cooking.timers
    said = ""
    if timers is not None:
        said = timers.answer_left(cooking.owner(session), phrase) or ""
    if await cooking.on_text(event, member, phrase):
        return Heard(words, said)
    if timers is not None and await timers.on_text(event, member, phrase):
        return Heard(words, said)
    return Heard(words, ask=True)
