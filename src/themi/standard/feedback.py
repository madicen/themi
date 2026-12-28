"""Bug reports and ideas from the chat: /bug, /idea and the `log_feedback` tool.

Family testing turns into work items. Each report keeps a snapshot of what was
going on when it was sent, so it can be looked into later without asking:

- the message the person replied to (Telegram's Reply), if any
- the reply it's about (that message's, else the latest): its tools, and the
  tool groups it was offered and added (P4)
- the recent conversation, what's waiting on them, their settings and pauses
- their AI backend for conversation (never keys), Themi's version
- Themi's recent log lines, redacted

No energy numbers go in: those stay inside the energy package.

`themi feedback` prints the new reports as Markdown to paste into a Claude
session, and `themi feedback --done <id>...` marks them reviewed.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from themi import __version__, clock
from themi.accounts import Member
from themi.ai.settings import AITask
from themi.channels.events import InboundEvent, Picture
from themi.channels.outbox import Priority
from themi.core import keys
from themi.core.calendar_view import CalendarPreferences
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.core.wording import name_key
from themi.localtime import to_local, to_utc_iso
from themi.logs import recent_logs, redact
from themi.modules import Module, ModuleContext, Said, as_job, icons
from themi.modules.groups import BEHIND_THE_SCENES
from themi.standard.checkin_reviews import CheckinReviewsPreferences
from themi.standard.day_summary import DaySummaryPreferences
from themi.standard.wrong_replies import ReplyReview, reply_for_message
from themi.storage.db import Database
from themi.storage.secrets import Cipher

if TYPE_CHECKING:
    from themi.core.services import Services

Kind = Literal["bug", "idea"]
CONVERSATION_MESSAGES = 30
LOG_LINES = 60

THANKS = {
    "bug": "Noted, thanks. Bug report #{id} is saved with our last few messages, so it can be "
    "looked into.",
    "idea": "Love it. Idea #{id} is saved, along with our last few messages for context.",
}
HOW_TO = {
    "bug": "Happy to note it down. /bug followed by a few words works, for example: /bug the "
    "grocery list answer was wrong. Using Reply on the message in question helps too.",
    "idea": "Happy to note it down. /idea followed by a few words works, for example: /idea a "
    "weekly summary on Sundays.",
}
NAMES = {"bug": "Bug", "idea": "Idea"}
# F34o: screenshots kept with a report, encrypted.
MAX_PICTURES = 3
MAX_PICTURE_BYTES = 5 * 1024 * 1024
PICTURE_DAYS = 60
WITH_PICTURE = {1: " Your screenshot is saved with it.", 2: " Your screenshots are saved with it."}
# "that's a bug" after a picture means the picture (F34l keeps it in memory for a while).
POINTS_AT = re.compile(
    r"\b(?:that|this|it|these|those|the (?:picture|screenshot|photo|image))\b", re.IGNORECASE
)
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}


@dataclass(frozen=True)
class KeptFile:
    """A report's picture, decrypted, for the operator (`themi feedback --pictures`)."""

    id: int
    feedback_id: int
    mime_type: str
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class FeedbackItem:
    id: int
    member_id: int | None
    kind: Kind
    text: str
    context: dict[str, Any]
    status: str
    created_at: datetime
    member_name: str = ""  # F101k: from the row, for a snapshot without them
    local_time: str = ""


class FeedbackBook:
    """Storage and the Markdown report. Needs only the database, so the CLI can use it."""

    def __init__(self, db: Database, cipher: Cipher | None = None) -> None:
        self.db = db
        self.cipher = cipher  # F34o: for the pictures; none, and none are kept

    def record(self, member_id: int, kind: Kind, text: str, context: dict[str, Any]) -> int:
        return self.db.execute(
            "INSERT INTO feedback (member_id, kind, text, context, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (member_id, kind, text.strip(), json.dumps(context), to_utc_iso(clock.now())),
        )

    def attach(self, feedback_id: int, member_id: int, pictures: Sequence[Picture]) -> int:
        """F34o: keep up to three pictures with the report, encrypted. Returns how many."""
        if self.cipher is None:
            return 0
        kept = 0
        for picture in pictures[:MAX_PICTURES]:
            if len(picture.data) > MAX_PICTURE_BYTES:
                continue
            self.db.execute(
                "INSERT INTO feedback_pictures (feedback_id, member_id, mime_type, data, "
                "created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    feedback_id,
                    member_id,
                    picture.mime_type,
                    self.cipher.encrypt_bytes(picture.data),
                    to_utc_iso(clock.now()),
                ),
            )
            kept += 1
        return kept

    def picture_counts(self) -> dict[int, int]:
        rows = self.db.query(
            "SELECT feedback_id, COUNT(*) AS n FROM feedback_pictures GROUP BY feedback_id"
        )
        return {r["feedback_id"]: r["n"] for r in rows}

    def pictures(self, feedback_ids: Sequence[int]) -> list[KeptFile]:
        """The reports' pictures, decrypted (the CLI writes them to a folder)."""
        if self.cipher is None or not feedback_ids:
            return []
        marks = ", ".join("?" for _ in feedback_ids)
        rows = self.db.query(
            f"SELECT * FROM feedback_pictures WHERE feedback_id IN ({marks}) ORDER BY id",
            tuple(feedback_ids),
        )
        return [
            KeptFile(
                r["id"], r["feedback_id"], r["mime_type"], self.cipher.decrypt_bytes(r["data"])
            )
            for r in rows
        ]

    def forget_pictures(self, days: int = PICTURE_DAYS) -> int:
        """F34o: pictures go after 60 days, reviewed or not."""
        cutoff = to_utc_iso(clock.now() - timedelta(days=days))
        return self.db.update("DELETE FROM feedback_pictures WHERE created_at < ?", (cutoff,))

    def items(self, include_reviewed: bool = False) -> list[FeedbackItem]:
        where = "" if include_reviewed else "WHERE status = 'new'"
        rows = self.db.query(f"SELECT * FROM feedback {where} ORDER BY created_at, id")
        names = {r["id"]: r["name"] for r in self.db.query("SELECT id, name FROM members")}
        timezone = str(self.db.scalar("SELECT timezone FROM family") or "UTC")
        return [
            FeedbackItem(
                r["id"],
                r["member_id"],
                r["kind"],
                r["text"],
                json.loads(r["context"]),
                r["status"],
                datetime.fromisoformat(r["created_at"]),
                names.get(r["member_id"], ""),
                local_text(datetime.fromisoformat(r["created_at"]), timezone),
            )
            for r in rows
        ]

    def mark_reviewed(self, ids: Sequence[int]) -> int:
        if not ids:
            return 0
        marks = ", ".join("?" for _ in ids)
        marked = self.db.update(
            f"UPDATE feedback SET status = 'reviewed', reviewed_at = ? "
            f"WHERE status = 'new' AND id IN ({marks})",
            (to_utc_iso(clock.now()), *ids),
        )
        # F34o: a reviewed report's pictures are deleted.
        self.db.execute(f"DELETE FROM feedback_pictures WHERE feedback_id IN ({marks})", tuple(ids))
        return marked

    def report(self, items: Sequence[FeedbackItem]) -> str:
        if not items:
            return "No new feedback.\n"
        bugs = sum(1 for i in items if i.kind == "bug")
        lines = [
            "# Themi feedback from the family chat",
            "",
            f"{bugs} bug report(s) and {len(items) - bugs} idea(s), oldest first. Each was sent "
            "to Themi with /bug, /idea or in plain words, and carries a snapshot of the "
            "conversation and Themi's state when it was sent. Times are the family's local time.",
        ]
        counts = self.picture_counts()
        for item in items:
            lines += ["", *_item_lines(item, counts.get(item.id, 0))]
        return "\n".join(lines) + "\n"


def picture_name(item_id: int, kept: KeptFile, n: int) -> str:
    """The file a report's picture is written to: "bug-182-1.png"."""
    return f"report-{item_id}-{n}.{EXTENSIONS.get(kept.mime_type, 'img')}"


def local_text(moment: datetime, timezone: str) -> str:
    return to_local(moment, timezone).strftime("%a %d %b %Y %H:%M %Z")


def _cooking_lines(cooking: dict[str, Any]) -> list[str]:
    """F101k: what the step showed when a cooking note was left, and the fix Themi made."""
    shown = cooking.get("shown") or {}
    lines = []
    if cooking.get("step_text"):
        lines += ["", f"**Step {cooking.get('step', '?')}:**", f"> {cooking['step_text']}"]
    for key, words in (("amounts", "Ingredients shown"), ("timers", "Timers shown"),
                       ("prep", "Prep shown")):  # fmt: skip
        if key in shown:
            lines += ["", f"**{words}:** {'; '.join(shown[key]) or 'none'}"]
    fix = cooking.get("fixed") or cooking.get("fix")
    if fix and cooking.get("kind") == "display":  # any other kind's is a change still to decide
        said = fix if isinstance(fix, str) else json.dumps(fix, ensure_ascii=False)
        lines += ["", f"**Themi's fix:** {said}"]
    return lines


def _item_lines(item: FeedbackItem, pictures: int = 0) -> list[str]:
    ctx = item.context
    cooking = ctx.get("cooking") or {}
    when = ctx.get("local_time") or item.local_time
    who = ctx.get("member", {}).get("name") or item.member_name or "someone"
    status = "" if item.status == "new" else f" ({item.status})"
    lines = [
        f"## {NAMES[item.kind]} #{item.id} from {who}, {when}{status}",
        "",
        *(f"> {line}" for line in item.text.splitlines() or [""]),
        "",
        f"Sent via {ctx.get('via') or ('a cooking note' if cooking else 'chat')}. "
        f"Themi {ctx.get('version', '?')}.",
        *(_cooking_lines(cooking) if cooking else ()),
    ]
    if pictures:  # F34o
        files = ", ".join(f"report-{item.id}-{n}.*" for n in range(1, pictures + 1))
        lines += [
            "",
            f"**Screenshots:** {pictures} sent with it ({files}); `themi feedback --pictures "
            "<folder>` writes them there.",
        ]
    replied = ctx.get("replied_to")
    if replied:
        lines += ["", f"**In reply to** this message ({replied['at']}, {replied['kind']}):"]
        lines += [f"> {line}" for line in replied["text"].splitlines()]
    reply = ctx.get("reply")
    if reply:
        groups = (
            "not recorded" if reply["groups"] is None else ", ".join(["core", *reply["groups"]])
        )
        added = (
            f"; added later: {', '.join(reply['groups_added'])}" if reply["groups_added"] else ""
        )
        lines += [
            "",
            f"**About reply {reply['id']}:** tools run: {', '.join(reply['tools']) or 'none'}; "
            f"groups offered: {groups}{added}.",
        ]
        for n, call in enumerate(reply.get("calls", []), 1):
            said = call["result"].replace("\n", " ")
            lines.append(f"{n}. {call['name']} {call['arguments']} → {said}")
        for shaped in reply.get("shaped", []):
            before = shaped["before"].replace("\n", " ")
            after = shaped["after"].replace("\n", " ")
            lines.append(f'Gentle phrasing changed "{before}" to "{after}".')
    if ctx.get("conversation"):
        lines += ["", "**Recent conversation:**", "", "```"]
        for m in ctx["conversation"]:
            speaker = who if m["direction"] == "in" else "Themi"
            kind = "" if m["kind"] == "chat" else f" ({m['kind']})"
            text = m["text"].replace("\n", "\n    ")
            lines.append(f"[{m['at']}] {speaker}{kind}: {text}")
        lines.append("```")
    if ctx.get("open_items"):
        lines += ["", "**Open items:**", *(f"- {i}" for i in ctx["open_items"])]
    settings = ctx.get("settings")
    if settings:
        lines += ["", "**Settings:** " + "; ".join(f"{k}: {v}" for k, v in settings.items())]
    if ctx.get("ai"):
        backends = ", ".join(
            f"{b['label']} ({b['kind']}, {b['model']}, key {'set' if b['has_key'] else 'missing'})"
            for b in ctx["ai"]
        )
        lines += ["", f"**AI for conversation:** {backends}"]
    if ctx.get("log"):
        lines += ["", f"**Themi log** (last {len(ctx['log'])} lines):", "", "```"]
        lines += ctx["log"]
        lines.append("```")
    return lines


class FeedbackChat:
    """The chat side: commands, the tool, and the snapshot taken with each report."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.book = FeedbackBook(services.store.db, services.store.cipher)

    def install(self) -> None:
        s = self.services
        s.add_event_command("/bug", self.on_bug, "Report something that went wrong")
        s.add_event_command("/idea", self.on_idea, "Suggest an improvement to Themi")
        s.tools.register(log_feedback)
        s.provide(keys.feedback, self)

    async def on_bug(self, event: InboundEvent, argument: str) -> None:
        await self._on_command(event, argument, "bug")

    async def on_idea(self, event: InboundEvent, argument: str) -> None:
        await self._on_command(event, argument, "idea")

    async def _on_command(self, event: InboundEvent, argument: str, kind: Kind) -> None:
        member = self.services.store.get_member(event.member.id)
        if not argument:
            await self.services.outbox.send(member, HOW_TO[kind], priority=Priority.REPLY)
            return
        pictures = self.pictures_for(member, event.picture, argument)
        item_id = self.record(
            member, kind, argument, f"/{kind}", event.reply_to_message_id, pictures=pictures
        )
        thanks = THANKS[kind].format(id=item_id) + self._kept_words(item_id)
        await self.services.outbox.send(member, thanks, priority=Priority.REPLY)

    def pictures_for(self, member: Member, sent: Picture | None, words: str) -> list[Picture]:
        """F34o: the picture sent with the report, or, when the report points at it ("that
        got cut off"), the one they sent just before."""
        if sent is not None:
            return [sent]
        before = self.services.kept_pictures.peek(member.id)
        return [before] if before is not None and POINTS_AT.search(words) else []

    def _kept_words(self, item_id: int) -> str:
        count = self.book.picture_counts().get(item_id, 0)
        return WITH_PICTURE[min(count, 2)] if count else ""

    def record(
        self,
        member: Member,
        kind: Kind,
        text: str,
        via: str,
        reply_to_message_id: int | None = None,
        *,
        pictures: Sequence[Picture] = (),
    ) -> int:
        context = self.snapshot(member, via, reply_to_message_id)
        item_id = self.book.record(member.id, kind, redact(text), context)
        self.book.attach(item_id, member.id, pictures)  # F34o
        return item_id

    def snapshot(
        self, member: Member, via: str, reply_to_message_id: int | None = None
    ) -> dict[str, Any]:
        s = self.services
        family = s.store.get_family()
        timezone = family.timezone if family else "UTC"

        conversation = [
            {
                "at": to_local(m.created_at, timezone).strftime("%a %H:%M"),
                "direction": m.direction,
                "kind": m.kind,
                "text": redact(m.text),  # no sign-in links or keys in a report
            }
            for m in s.store.recent_messages(member.id, CONVERSATION_MESSAGES)
            if m.kind not in ("aside", "safety")  # BO3
        ]
        return {
            "version": __version__,
            "via": via,
            "captured_at": to_utc_iso(clock.now()),
            "local_time": local_text(clock.now(), timezone),
            "member": {"id": member.id, "name": member.name, "role": member.role.value},
            "replied_to": self._replied_to(member, reply_to_message_id, timezone),
            "reply": self._reply(member, reply_to_message_id),
            "conversation": conversation,
            "open_items": [item.summary for item in s.open_items(member)],
            "settings": self._settings(member, timezone),
            "ai": self._ai(member),
            "log": recent_logs.tail(LOG_LINES),
        }

    def _replied_to(
        self, member: Member, message_id: int | None, timezone: str
    ) -> dict[str, str] | None:
        if message_id is None:
            return None
        row = self.services.store.db.one(
            "SELECT * FROM message_log WHERE member_id = ? AND telegram_message_id = ? "
            "AND kind != 'edit' ORDER BY id DESC LIMIT 1",  # newest: dev runs reuse numbers
            (member.id, message_id),
        )
        if row is None:
            return {"at": "?", "kind": "unknown", "text": f"(message {message_id}, not in the log)"}
        moment = to_local(datetime.fromisoformat(row["created_at"]), timezone)
        return {
            "at": moment.strftime("%a %H:%M"),
            "kind": f"{'from Themi' if row['direction'] == 'out' else 'their own'} {row['kind']}",
            "text": "" if row["kind"] in ("aside", "safety") else redact(row["text"]),
        }

    def _reply(self, member: Member, message_id: int | None) -> dict[str, Any] | None:
        """The model reply a report is about: the one that sent the message it replies to,
        else the latest."""
        db = self.services.store.db
        reply_id = reply_for_message(db, member.id, message_id) if message_id else None
        if reply_id is None:
            reply_id = db.scalar("SELECT MAX(id) FROM replies WHERE member_id = ?", (member.id,))
        reply = ReplyReview(db).get(reply_id) if reply_id else None
        if reply is None:
            return None
        calls = db.query(  # bug #110: what each was given and said back
            "SELECT name, arguments, result FROM reply_tools WHERE reply_id = ? ORDER BY id",
            (reply.id,),
        )
        shaped = [  # F30b: what the gentle-phrasing shield changed, before and after
            row
            for row in self.services.outbox.find(reply_id=reply.id)
            if row["sent_text"] is not None and row["sent_text"] != row["text"]
        ]
        return {
            "id": reply.id,
            "shaped": [{"before": r["text"], "after": r["sent_text"]} for r in shaped],
            "tools": list(reply.tools),
            "calls": [c for c in calls if c["arguments"] is not None],
            "groups": None if reply.groups is None else list(reply.groups),
            "groups_added": list(reply.groups_added),
        }

    def _settings(self, member: Member, timezone: str) -> dict[str, str]:
        pauses = self.services.outbox.pauses.active(member)
        store = self.services.store  # CR7a, CR7b1: each module's own, or its defaults
        models = {m.module: m for m in self.services.preference_models}  # CR10a: no import
        chart_model = next(  # the chore chart's, when it's loaded (CR21b: found, not named)
            (m for m in models.values() if "chart_limit" in m.model_fields), None
        )
        chart: Any = store.preferences(member.id, chart_model) if chart_model else None
        reviews = store.preferences(member.id, CheckinReviewsPreferences)
        summary = store.preferences(member.id, DaySummaryPreferences)
        noise: Any = store.preferences(member.id, models["gmail"]) if "gmail" in models else None
        travel: Any = store.preferences(member.id, models["travel"]) if "travel" in models else None
        calendar = store.preferences(member.id, CalendarPreferences)
        return {
            "quiet hours": f"{member.quiet_start:%H:%M}-{member.quiet_end:%H:%M}",
            "daily message limit": str(member.daily_limit),
            "phrasing": member.phrasing
            + (f" ({member.phrasing_notes})" if member.phrasing_notes else ""),
            "gentle phrasing": f"strength {member.pda_strength}" if member.pda_enabled else "off",
            "check-in reviews": "on" if reviews.checkin_reviews else "off",
            "chores on the chart at a time": (
                str(chart.chart_limit or "no limit")
                + ("" if chart.chart_counts_shared else " (shared chores don't count)")
            )
            if chart is not None
            else "no chart",
            "morning summary": summary.morning_summary.strftime("%H:%M")
            if summary.morning_summary
            else "off",
            "noise emails": noise.noise_emails.replace("_", " ") if noise else "no email",
            "leave heads-up": f"on, {travel.getting_ready_minutes} min to get ready"
            if travel and travel.leave_heads_up
            else "off",
            "set-up notes on events": "on" if calendar.setup_note else "off",
            "calendar details seen by": {
                "me": "them only",
                "partner": "them and their partners",
                "people": "them and people they picked",
            }[calendar.calendar_details]
            + (", and on the wall" if calendar.wall_details else ""),
            "tracking": ", ".join(
                f"{k} {'on' if v else 'off'}" for k, v in member.tracking.items()
            ),
            "pauses": ", ".join(
                f"{p.topic} until {to_local(p.until, timezone):%a %H:%M}" for p in pauses
            )
            or "none",
            "busy times": "; ".join(b.label() for b in member.busy_times) or "none",
            "timezone": timezone,
        }

    def _ai(self, member: Member) -> list[dict[str, Any]]:
        ai = self.services.ai_settings
        backends = []
        for entry in ai.chain(member.id, AITask.CONVERSATION):
            backend = ai.get_backend(entry.backend_id)
            backends.append(
                {
                    "label": backend.label,
                    "kind": backend.kind,
                    "model": entry.model or backend.model,
                    "has_key": backend.has_key,
                }
            )
        return backends


@tool(
    "log_feedback",
    "Save a bug report or an idea about Themi itself, when the person says something went "
    "wrong with Themi or suggests how Themi could work better ('that's a bug', 'it would be "
    "nice if you...'). Not for household tasks or reminders, and not for being "
    "told what something is or whose it is ('the Robin is our boat'): that's remember_fact. "
    "The recent conversation is saved with it automatically.",
    {
        "kind": {"type": "string", "enum": ["bug", "idea"]},
        "summary": {
            "type": "string",
            "description": "What went wrong or what they'd like, in their words where possible.",
        },
    },
)
async def log_feedback(ctx: ToolContext, args: dict[str, Any]) -> str:
    chat = ctx.services.maybe(keys.feedback)
    if chat is None:
        return "Feedback isn't set up on this server."
    if only_a_fact(ctx.request_text):  # F101j (bug #355)
        raise ToolFailed(
            "Not saved: their message only says what something is, which isn't about how Themi "
            "works. Save it with remember_fact and say back what you'll remember."
        )
    copied = _copied_report(ctx, str(args.get("summary") or ""))
    if copied is not None:  # F82e (bug #330): an old report's text, for "1 minute"
        raise ToolFailed(
            f"Not saved: that's report #{copied}'s text, and their message doesn't say it. "
            "Reply to what they said."
        )
    sent = ctx.image if ctx.picture else None
    pictures = chat.pictures_for(ctx.member, sent, ctx.request_text)
    item_id = chat.record(
        ctx.member, args["kind"], args["summary"], "plain words (log_feedback)", pictures=pictures
    )
    kept = " Their screenshot is saved with it; say so." if pictures else ""
    what = {"bug": "Bug report", "idea": "Idea"}[str(args["kind"])]
    return f'Saved. Say it as it is: "{what} #{item_id} is saved."{kept}'


# F101j (bug #355): "the Whoosh and the A.I. are our litter boxes" was saved as a bug.
IS_A = re.compile(
    r"^(?:(?:fyi|btw|by the way|so|oh|ok|okay|hey themi|hey|hi|remember)[,:]?\s+(?:that\s+)?)*"
    r"(?!(?:this|that|it|these|those|there|here|what|which|who|why|how|when|where)\b)"
    r"(?P<what>[^?!\n]{2,80}?)\s+(?:is|are)\s+"
    r"(?:our|my|the|his|her|their|a|an|[A-Z][\w.]*['\u2019]s)\s+"
    r"(?P<kind>[\w'\u2019 -]{2,60})[.!]?$",
    re.IGNORECASE,
)
ABOUT_THEMI = re.compile(
    r"\b(?:themi|you|your|bugs?|buggy|issues?|problems?|ideas?|features?|wrong|broken|mistakes?|"
    r"errors?|mess|pain|missing|same|should|shouldn'?t|not|never|still|again|instead|too|"
    r"\w+n['\u2019]t|pages?|screens?|buttons?|cards?|menus?|apps?|alerts?|messages?|notifications?|"
    r"reminders?|timers?|displays?|dashboards?|popups?|banners?|words?|wording|texts?|"
    r"colou?rs?|fonts?|better|nice|good|bad|annoying|confusing)\b",
    re.IGNORECASE,
)


def only_a_fact(said: str) -> bool:
    """The whole message says what something is, or whose ("the Robin is our boat"), with no
    word of Themi, of what it shows or of anything wrong."""
    words = " ".join(said.split())
    return bool(IS_A.match(words)) and not ABOUT_THEMI.search(words)


COPY_WINDOW = timedelta(days=7)


def _copied_report(ctx: ToolContext, summary: str) -> int | None:
    """F82e: the id of this person's report from the last week whose text the summary
    repeats (case and spacing aside), when their message doesn't say it; else None. "Same
    bug again, the alert bar is still on top" says it, and is saved."""
    said = " ".join(summary.lower().split())
    if not said:
        return None
    rows = ctx.services.store.db.query(
        "SELECT id, text FROM feedback WHERE member_id = ? AND created_at >= ? ORDER BY id DESC",
        (ctx.member.id, to_utc_iso(clock.now() - COPY_WINDOW)),
    )
    message = name_key(ctx.request_text)
    for row in rows:
        if " ".join(str(row["text"]).lower().split()) != said:
            continue
        words = [w for w in name_key(summary).split() if len(w) > 3]
        if words and sum(w in message.split() for w in words) * 2 >= len(words):
            return None  # their message says it again
        return int(row["id"])
    return None


__all__ = ["FeedbackBook", "FeedbackChat", "FeedbackItem", "log_feedback"]


class FeedbackModule(Module):
    """Bug reports and ideas from chat (/bug, /idea)."""

    name = "feedback"
    title = "Feedback"
    group = BEHIND_THE_SCENES
    icon = icons.PEN
    summary = "Bug reports and ideas sent from chat with /bug and /idea."
    sample = (
        Said("/idea a weekly summary on Sundays", me=True),
        Said("Love it. Idea #12 is saved, along with our last few messages for context."),
    )

    def install(self, ctx: ModuleContext) -> None:
        feedback = ctx.provide(FeedbackChat(ctx.services))
        feedback.install()
        # F34o: a report's screenshots go after 60 days, reviewed or not
        ctx.periodic(
            "feedback.forget_pictures", timedelta(days=1), as_job(feedback.book.forget_pictures)
        )
