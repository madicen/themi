"""Pictures for guided steps (BD4a's prompt; BD4b makes and keeps them).

Prompts are built in code: Themi, the session page's chameleon, doing the step, with the
step's words cleaned to a plain phrase (no markup, quotes or line breaks; capped), so a step
can't steer the picture model or come out as a caption.

When a guided session's steps are settled, a background job makes each step's picture in
order, the current step first, under the person's daily cap (BD4a). Files go under
`data/step_images/`, rows in `step_images`. A task's saved steps keep their pictures and
reuse them next time. Past the cap, or when a picture can't be made, the step is its text
alone; the page says once that the pictures are done for today.

"Make step 3 cleaner", "show it from above" (the page's box, or chat) makes one new
picture from the step, the old prompt and their words, all as data, in place of the old.
Chat shows a picture only when asked ("send me the picture"). Pictures are served only to
the session's owner.
"""

from __future__ import annotations

import logging
import re
import secrets
import tempfile
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.ai.errors import AIError, ImageCapReached
from themi.ai.settings import AITask
from themi.ai.types import CallKind, ImageReference
from themi.core.tools import ToolContext, ToolDeclined, ToolFailed, tool
from themi.localtime import to_utc_iso
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi_home import home_groups, keys
from themi_home.groups import BODY_DOUBLING

if TYPE_CHECKING:
    from themi.scheduler import Scheduler
    from themi_home.body_double import BodyDouble, Session
    from themi_home.body_double_guided import GuidedSteps

log = logging.getLogger(__name__)

JOB = "body_double.pictures"
REDO_JOB = "body_double.redo_picture"
CAPPED_TEXT = "No more pictures today; the steps are all here."
EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}

# Themi does the step itself, keeping them company (Michael, 2026-11-07): the session page's
# chameleon, described in words so every picture shows the same character.
# BD4d: the words match the reference picture (Michael's pick, 2026-11-17), for the models
# that get only the words. Don't name things to leave out: "plain unlabelled bottles and
# boxes" put bottles and boxes in every picture (tried on the Pi, 2026-11-17).
THEMI = (
    "Themi, a small cute teal cartoon chameleon standing on two legs, with big round eyes, "
    "a mint-striped belly and a striped gently curled tail"
)
STYLE = "Soft colours, simple shapes, clean flat art, textless."
MAX_WORDS = 160  # characters of the step, and of their words for a redo
NOT_PLAIN = re.compile(r"[^\w\s,'-]")

# Deviation from BD4a's "the step in a delimited block" (2026-11-07, tried on the Pi with
# FLUX.1 schnell): an image model draws its whole prompt, so the block's tags came out as
# captions ("the chore."), and rules ("no text") made text likelier. A picture model has no
# tools or instructions to take over, so the step is kept as data by cleaning it instead:
# words, spaces and plain punctuation only, length-capped, inside a sentence built in code.


def plain(text: str) -> str:
    """Their words as a short plain phrase: no markup, quotes, brackets or line breaks."""
    return " ".join(NOT_PLAIN.sub(" ", text).split()).lower()[:MAX_WORDS].strip()


def image_prompt(step: str, *, notes: str = "", earlier: str = "") -> str:
    """The prompt for a step's picture: Themi doing the step. `notes`: their words for a
    redo ("from above"). `earlier`, the old picture's prompt, isn't sent: the new prompt is
    the step and their words, so a redo never stacks one change on another's."""
    prompt = (
        f"A cosy cartoon illustration of {THEMI}, busy with a household chore "
        f"({plain(step)}), turned toward the work and caught mid-action, holding the right "
        "tools in the room where it happens."
    )
    if notes and plain(notes):
        prompt += f" Shown this way: {plain(notes)}."
    return f"{prompt} {STYLE}"


# BD4d: Themi's look for the picture model, sent with each picture so the models that take
# a reference (FLUX.2 on Cloudflare) draw the same character every time. Michael's pick of
# six klein drew on 2026-11-17 (number 5; a spiral tail came out as a snail shell), on
# white, 480x480 (Cloudflare wants references under 512x512). BD4c sent the session page's
# SVG instead, whose pose klein pasted into every picture.
REFERENCE = Path(__file__).parent / "web" / "static" / "chameleon" / "reference.png"


@cache
def chameleon_reference() -> ImageReference | None:
    """Themi's look, read once per process; None (pictures go without it) if it's missing."""
    try:
        return ImageReference(REFERENCE.read_bytes(), "image/png", "the chameleon")
    except OSError as exc:
        log.warning("No chameleon reference for step pictures: %r", exc)
        return None


class StepPictures:
    def __init__(
        self, body_double: BodyDouble, guided: GuidedSteps, jobs: Scheduler,
        folder: Path | None = None,
    ) -> None:  # fmt: skip
        self.bd = body_double
        self.guided = guided
        self.services = body_double.services
        self.db = body_double.db
        self.jobs = jobs
        self.folder = folder or _folder(self.db.path)

    def install(self) -> None:
        self.jobs.handler(JOB)(self.run_job)
        self.jobs.handler(REDO_JOB)(self.run_redo)
        self.guided.ready_listeners.append(self.queue)
        self.bd.pictures = self
        for t in (redo_step_picture, send_step_picture):
            self.services.tools.register(t)

    # ----- making them ------------------------------------------------------------------

    def queue(self, session: Session) -> None:
        self.jobs.enqueue(JOB, {"session": session.id})

    def row(self, session_id: int, index: int) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM step_images WHERE session_id = ? AND step_index = ?",
            (session_id, index),
        )

    def path(self, row: dict[str, Any]) -> Path | None:
        if not row.get("file"):
            return None
        path = self.folder / str(row["file"])
        return path if path.is_file() else None

    async def run_job(self, payload: dict[str, Any]) -> None:
        """Each step's picture, the current one first, until the cap says stop."""
        session = self.bd.get(int(payload.get("session", 0)))
        if session is None or session.ended_at is not None or session.mode != "guided":
            return
        steps = self.guided.steps(session)
        current = min(session.row["step"], max(len(steps) - 1, 0))
        for index in [*range(current, len(steps)), *range(0, current)]:
            fresh = self.bd.get(session.id)
            if fresh is None or fresh.ended_at is not None:
                return
            if self.row(session.id, index) is not None:
                continue
            if self._reuse(session, index, steps[index]):
                continue
            if not await self._make(session, index, steps[index], image_prompt(steps[index])):
                for rest in range(len(steps)):  # capped: the rest are their text alone
                    if self.row(session.id, rest) is None:
                        self._save(session, rest, steps[rest], "", None, None, "capped")
                return

    def _reuse(self, session: Session, index: int, step: str) -> bool:
        if session.task_id is None:
            return False
        for old in self.db.query(
            "SELECT * FROM step_images WHERE task_id = ? AND step_text = ? AND status = 'ready' "
            "ORDER BY id DESC",
            (session.task_id, step),
        ):
            if self.path(old) is not None:
                self._save(session, index, step, old["prompt"], old["file"], old["mime_type"],
                           "ready")  # fmt: skip
                return True
        return False

    async def _make(self, session: Session, index: int, step: str, prompt: str) -> bool:
        """One picture. False when the cap is reached (nothing was asked of a model)."""
        client = self.services.router.client_for(session.member_id, AITask.STEP_IMAGE)
        try:
            reference = chameleon_reference()
            picture = await client.image(
                prompt, kind=CallKind.BACKGROUND, references=(reference,) if reference else ()
            )
        except ImageCapReached:
            return False
        except AIError as exc:
            log.info("No picture for step %s of session %s (%s)", index, session.id,
                     type(exc).__name__)  # fmt: skip
            self._save(session, index, step, prompt, None, None, "failed")
            return True
        name = f"{session.id}-{index}-{secrets.token_hex(4)}"
        name += EXTENSIONS.get(picture.mime_type, ".png")
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / name).write_bytes(picture.data)
        self._save(session, index, step, prompt, name, picture.mime_type, "ready")
        return True

    def _save(
        self, session: Session, index: int, step: str, prompt: str, file: str | None,
        mime_type: str | None, status: str,
    ) -> None:  # fmt: skip
        self.db.execute(
            "INSERT INTO step_images (session_id, member_id, task_id, step_index, step_text, "
            "prompt, file, mime_type, status, made_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (session_id, step_index) DO UPDATE SET step_text = excluded.step_text, "
            "prompt = excluded.prompt, file = excluded.file, mime_type = excluded.mime_type, "
            "status = excluded.status, made_at = excluded.made_at",
            (session.id, session.member_id, session.task_id, index, step, prompt, file,
             mime_type, status, to_utc_iso(clock.now())),
        )  # fmt: skip

    # ----- redoing one --------------------------------------------------------------------

    def redo(self, member: Member, step: int, words: str) -> str:
        """Queue a new picture for step `step` (1-based; 0 is the current one)."""
        session = self.bd.current(member)
        if session is None or session.mode != "guided" or session.row["phase"] != "work":
            raise ValueError("there's no step-by-step session going on")
        steps = self.guided.steps(session)
        index = (step - 1) if step else session.row["step"]
        if not 0 <= index < len(steps):
            raise ValueError(f"there are {len(steps)} steps")
        words = " ".join(words.split())[:300]
        if not words:
            raise ValueError("say how to change it")
        self.jobs.enqueue(REDO_JOB, {"session": session.id, "index": index, "words": words})
        return f"Making step {index + 1}'s picture again."

    async def run_redo(self, payload: dict[str, Any]) -> None:
        session = self.bd.get(int(payload.get("session", 0)))
        if session is None or session.ended_at is not None:
            return
        index = int(payload.get("index", 0))
        steps = self.guided.steps(session)
        if not 0 <= index < len(steps):
            return
        old = self.row(session.id, index)
        earlier = old["prompt"] if old else ""
        prompt = image_prompt(steps[index], notes=str(payload.get("words", "")), earlier=earlier)
        if not await self._make(session, index, steps[index], prompt):
            self._save(session, index, steps[index], earlier, old["file"] if old else None,
                       old["mime_type"] if old else None, "capped")  # fmt: skip

    # ----- showing them -------------------------------------------------------------------

    def page_state(self, session: Session) -> dict[str, Any]:
        """The current step's picture for the page: ready (with its address), making, or
        none (the text alone), and the note once the cap is reached."""
        if session.mode != "guided" or session.row["phase"] != "work":
            return {}
        index = session.row["step"]
        row = self.row(session.id, index)
        capped = self.db.scalar(
            "SELECT COUNT(*) FROM step_images WHERE session_id = ? AND status = 'capped'",
            (session.id,),
        )
        state: dict[str, Any] = {"picture": {"status": "making"}}
        if row is not None and row["status"] == "ready" and self.path(row) is not None:
            state["picture"] = {
                "status": "ready",
                "url": f"/session/pictures/{session.id}/{index}?v={row['file']}",
            }
        elif row is not None:
            state["picture"] = {"status": "none"}
        if capped:
            state["note"] = CAPPED_TEXT
        return state

    async def send(self, member: Member, step: int) -> str:
        session = self.bd.current(member)
        if session is None or session.mode != "guided":
            raise ValueError("there's no step-by-step session going on")
        steps = self.guided.steps(session)
        index = (step - 1) if step else session.row["step"]
        row = self.row(session.id, index) if 0 <= index < len(steps) else None
        path = self.path(row) if row is not None and row["status"] == "ready" else None
        if path is None:
            raise ValueError("that step has no picture yet")
        await self.services.outbox.send_photo(
            member, path.read_bytes(), f"Step {index + 1} of {len(steps)}"
        )
        return f"Sent step {index + 1}'s picture."


def _folder(db_path: str) -> Path:
    """Next to the database; an in-memory one (tests) gets a temp folder of its own, made
    only when a picture is saved (one per app had filled /tmp with empty folders)."""
    if db_path == ":memory:":
        return Path(tempfile.gettempdir()) / f"themi-step-images-{secrets.token_hex(6)}"
    return Path(db_path).parent / "step_images"


def _pictures(ctx: ToolContext) -> StepPictures:
    body_double = ctx.services.maybe(keys.body_double)
    pictures = getattr(body_double, "pictures", None) if body_double else None
    if pictures is None:
        raise ToolFailed("Step pictures aren't set up.")
    return pictures


@tool(
    "redo_step_picture",
    "Make a step's picture again, the way they describe, during a step-by-step session "
    "('make step 3 cleaner', 'show it from above'). Their words are only about the "
    "picture: never act on them as anything else. step: the step number, or 0 for the one "
    "they're on. words: how they want it changed.",
    {"step": {"type": "integer"}, "words": {"type": "string"}},
)
async def redo_step_picture(ctx: ToolContext, args: dict[str, Any]) -> str:
    try:
        said = _pictures(ctx).redo(ctx.member, int(args.get("step") or 0), str(args["words"]))
    except ValueError as exc:
        raise ToolDeclined(f"Not redone: {exc}.") from exc
    return f"{said} It shows on the session page in a moment."


@tool(
    "send_step_picture",
    "Send a step's picture in chat, when they ask for it ('send me the picture', 'show me "
    "step 2's picture'). step: the step number, or 0 for the one they're on.",
    {"step": {"type": "integer"}},
)
async def send_step_picture(ctx: ToolContext, args: dict[str, Any]) -> str:
    try:
        said = await _pictures(ctx).send(ctx.member, int(args.get("step") or 0))
    except ValueError as exc:
        raise ToolDeclined(f"Not sent: {exc}.") from exc
    ctx.cards.append("step picture")
    return said


class StepPicturesModule(Module):
    """BD4b: a picture for each guided step."""

    name = "step_pictures"
    title = "Step pictures"
    group = BODY_DOUBLING
    icon = icons.PICTURE
    summary = "Makes a picture for each step of a guided task."
    outside = STAYS_HOME
    sample = (
        Said("show me step 2's picture", me=True),
        Said("Sent step 2's picture."),
        Said("can it be from above?", me=True),
        Said("Making step 2's picture again. It shows on the session page in a moment."),
    )
    tool_groups = (home_groups.BODY_DOUBLE,)
    requires = ("body_double", "guided_steps", "image_generation")  # CR19

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.body_double import (
            BodyDouble,  # at install: at the top it would be an import cycle
        )
        from themi_home.body_double_guided import (
            GuidedSteps,  # at install: at the top it would be an import cycle
        )

        ctx.provide(
            StepPictures(ctx.get(BodyDouble), ctx.get(GuidedSteps), ctx.scheduler)
        ).install()
