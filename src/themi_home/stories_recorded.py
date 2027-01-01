"""SY5: a story in a grown-up's own voice, recorded a sentence at a time on a phone.

The phone's browser turns each clip into plain 16-bit sound before it's sent, as what a phone
records (WebM, MP4) isn't what every other browser plays. It's checked here, kept encrypted, and
never goes to a model or to anything that copies a voice. Only whoever made a recording can change
it; they, or for a hard moment any of the child's guardians, can delete it.
"""

from __future__ import annotations

import hashlib
import io
import wave
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from themi.accounts import Member
    from themi_home.stories import Stories, Told

RATE = 24000
SHORTEST, LONGEST = 0.2, 30.0  # seconds of one sentence
BIGGEST = int(RATE * 2 * LONGEST) + 1000  # bytes


@dataclass(frozen=True)
class Recorded:
    member_id: int
    by: str
    in_use: bool
    done: frozenset[int]  # the sentences there are
    whole: bool


def _print(sentence: str) -> str:
    return hashlib.sha256(sentence.encode()).hexdigest()[:16]


def checked(data: bytes) -> bytes:
    """The sound, in a file written here: nothing else that came with it is kept."""
    if len(data) > BIGGEST:
        raise ValueError("That's too long: half a minute a sentence at most.")
    try:
        with wave.open(io.BytesIO(data)) as file:
            shape = (file.getnchannels(), file.getsampwidth(), file.getframerate())
            frames = file.readframes(file.getnframes())
    except (wave.Error, EOFError, ValueError, RuntimeError):
        raise ValueError("That isn't a recording Themi can play.") from None
    seconds = len(frames) / (RATE * 2)
    if shape != (1, 2, RATE) or len(frames) % 2:
        raise ValueError("That isn't a recording Themi can play.")
    if seconds > LONGEST:
        raise ValueError("That's too long: half a minute a sentence at most.")
    if seconds < SHORTEST:
        raise ValueError("That was too short to hear. Try it again.")
    return _wav(frames)


def _wav(frames: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(frames)
    return out.getvalue()


class StoryRecordings:
    def __init__(self, stories: Stories) -> None:
        self.stories = stories
        self.store = stories.services.store
        self.db = stories.db

    def of(self, told: Told) -> Recorded | None:
        row = self.db.one("SELECT * FROM stories_recorded WHERE story = ?", (told.key,))
        if row is None:
            return None
        said = told.sentences
        done = frozenset(
            r["n"]
            for r in self.db.query(
                "SELECT n, sentence FROM stories_recorded_parts WHERE recording = ?", (row["id"],)
            )
            if r["n"] < len(said) and r["sentence"] == _print(said[r["n"]])
        )
        by = self.store.get_member(row["member_id"])
        whole = len(done) == len(said)
        return Recorded(by.id, by.name, bool(row["in_use"]) and whole, done, whole)

    def in_use(self, told: Told) -> bool:
        found = self.of(told)
        return found is not None and found.in_use

    def sound(self, told: Told, n: int) -> bytes | None:
        """One sentence's, whether the recording is in use or still being made."""
        found = self.of(told)
        if found is None or n not in found.done:
            return None
        row = self.db.one(
            "SELECT sound FROM stories_recorded_parts p JOIN stories_recorded r "
            "ON r.id = p.recording WHERE r.story = ? AND p.n = ?",
            (told.key, n),
        )
        return self.store.cipher.decrypt_bytes(row["sound"]) if row else None

    def may_record(self, member: Member, told: Told) -> bool:
        found = self.of(told)
        if found is not None and found.member_id != member.id:
            return False
        return self.stories.may_change(member, told) and self.stories.may_see(member, told)

    def may_delete(self, member: Member, told: Told) -> bool:
        found = self.of(told)
        if found is None or member.is_child:
            return False
        theirs = told.child_id is not None and self.stories.may_change(member, told)
        return found.member_id == member.id or theirs

    def record(self, member: Member, told: Told, n: int, data: bytes) -> Recorded:
        if not self.may_record(member, told):
            raise PermissionError("Only whoever recorded this story can record it again.")
        if not 0 <= n < len(told.sentences):
            raise ValueError("That sentence isn't in the story.")
        sealed = self.store.cipher.encrypt_bytes(checked(data))
        with self.db.transaction():
            self.db.execute(
                "INSERT OR IGNORE INTO stories_recorded (story, member_id) VALUES (?, ?)",
                (told.key, member.id),
            )
            self.db.execute(
                "INSERT INTO stories_recorded_parts (recording, n, sentence, sound) "
                "VALUES ((SELECT id FROM stories_recorded WHERE story = ?), ?, ?, ?) "
                "ON CONFLICT (recording, n) DO UPDATE SET "
                "sentence = excluded.sentence, sound = excluded.sound",
                (told.key, n, _print(told.sentences[n]), sealed),
            )
        found = self.of(told)
        assert found is not None
        return found

    def use(self, member: Member, told: Told, *, on: bool) -> None:
        """Theirs, or Themi's voice back; the recording is kept either way."""
        found = self.of(told)
        if found is None or not (found.whole or not on):
            raise ValueError("There's a sentence still to record.")
        if not (self.may_record(member, told) or self.may_delete(member, told)):
            raise PermissionError("Only whoever recorded this story can do that.")
        self.db.execute(
            "UPDATE stories_recorded SET in_use = ? WHERE story = ?", (int(on), told.key)
        )

    def delete(self, member: Member, told: Told) -> None:
        if not self.may_delete(member, told):
            raise PermissionError("Only whoever recorded this story can do that.")
        self.forget(told.key)

    def forget(self, key: str) -> None:
        self.db.execute("DELETE FROM stories_recorded WHERE story = ?", (key,))
