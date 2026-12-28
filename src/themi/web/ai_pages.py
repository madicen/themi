"""My AI: each member's own backends, task chains and connection tests. (How long replies
take, P2a, is on the Development page now: dev_pages.)

Keys are write-only. The page never renders a key: only whether one is saved and (WS8) its
last four letters, to tell keys apart. Leaving the key field blank keeps the saved key;
"remove saved key" clears it.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import InvalidValue, Member, NotFound, PermissionDenied
from themi.ai.adapters import server_url
from themi.ai.breaker import BreakerState
from themi.ai.settings import ADAPTER_KINDS, AITask, Backend, RouteEntry
from themi.core.capabilities import IMAGE_GENERATION, VOICE_NOTES
from themi.storage.secrets import Secret
from themi.web.kit import Kit

MAX_CHAIN = 3
TASK_LABELS = {
    AITask.CONVERSATION: "Conversation",
    AITask.PDA_REWRITE: "Rewording messages gently",
    AITask.TRANSCRIPTION: "Voice notes",
    AITask.EMBEDDING: "Choosing which tools a message needs",
    AITask.EMAIL_TRIAGE: "Email triage",
    AITask.RECIPES: "Recipes",
    AITask.EXPENSE_SHEET_FIELDS: "Expense sheets",
    AITask.STRUCTURED_MISC: "Other quick jobs",
    AITask.BODY_DOUBLE_STEPS: "Steps for a guided session",
    AITask.STEP_IMAGE: "Pictures for guided steps",
    AITask.MUSIC_MIX: "Music made from a recipe's name",
}
# What a job is, where its name doesn't say: shown once it's open
TASK_HINTS = {
    AITask.EMBEDDING: "This needs an embedding model, not a chat one.",
    AITask.RECIPES: "Reading ingredients, prep and recipe pages.",
    AITask.EXPENSE_SHEET_FIELDS: "Working out the fields a new sheet has.",
    AITask.STRUCTURED_MISC: "Meal ideas, call scripts and the like.",
    AITask.STEP_IMAGE: "This needs an image model, like Gemini's or OpenAI's.",
}
# ST4: the jobs under headings
TASK_GROUPS = (
    (
        "Talking with you",
        (AITask.CONVERSATION, AITask.PDA_REWRITE, AITask.TRANSCRIPTION, AITask.EMBEDDING),
    ),
    (
        "Reading and sorting",
        (
            AITask.EMAIL_TRIAGE,
            AITask.RECIPES,
            AITask.EXPENSE_SHEET_FIELDS,
            AITask.STRUCTURED_MISC,
        ),
    ),
    (
        "Keeping you company",
        (AITask.BODY_DOUBLE_STEPS, AITask.STEP_IMAGE, AITask.MUSIC_MIX),
    ),
)
KIND_LABELS = {
    "gemini": "Gemini",
    "anthropic": "Claude",
    "ollama": "Ollama (local)",
    "lm_studio": "LM Studio (local)",
    "openai_compat": "Other OpenAI-compatible server",
    "cloudflare": "Cloudflare Workers AI (pictures only)",
}


# CR19: tasks that only run when a capability is loaded.
TASK_CAPABILITY = {AITask.TRANSCRIPTION: VOICE_NOTES, AITask.STEP_IMAGE: IMAGE_GENERATION}

MAX_IMAGE_CAP = 100
MAX_PICTURE_CAP = 500  # F34gb: pictures sent in chat


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app
    ai = app.ai_settings

    def shown(task: AITask) -> bool:
        """CR19: a task whose capability isn't loaded has nothing to set up."""
        needs = TASK_CAPABILITY.get(task)
        return needs is None or needs in app.services.capabilities

    def values(member: Member, **extra: Any) -> dict[str, Any]:
        home = app.router.home
        if home is None:  # TP3: with Private on, Gemini's free tier is no use to anyone
            ai.ensure_defaults(member.id)
        backends = ai.backends(member.id)
        chains = {}
        for task in AITask:
            entries = ai.chain(member.id, task)
            slots = [(e.backend_id, e.model or "") for e in entries]
            slots += [(None, "")] * (MAX_CHAIN - len(slots))
            chains[task] = slots[:MAX_CHAIN]
        loaded = app.services.ai_adapters  # CR19: the AI provider modules' kinds only
        return {
            "backends": backends,
            "chains": chains,
            # CV8: the chat and sidecar routes are kept in the database but not shown
            "task_labels": {t: w for t, w in TASK_LABELS.items() if shown(t)},
            "task_hints": TASK_HINTS,
            "task_groups": TASK_GROUPS,
            "kinds": [(k, KIND_LABELS[k]) for k in ADAPTER_KINDS if not loaded or k in loaded],
            "kind_labels": KIND_LABELS,
            "image_cap": app.services.router.image_cap(member.id),  # BD4a
            "picture_cap": picture_cap(member.id),  # F34gb
            "backend_chips": {b.id: backend_chips(b) for b in backends},
            "service_status": {b.id: status_of(member, b) for b in backends},
            # TP3: with Private on, the household's own server does what nobody set
            "unset": [t for t in TASK_LABELS if shown(t) and not ai.chain(member.id, t)]
            if home is None
            else [],
            "private": home is not None,
            **extra,
        }

    def status_of(member: Member, backend: Backend) -> tuple[str, str, str]:
        """WS8: (words, chip kind, the last test's line) for a backend's card."""
        home = app.router.home
        if home and home.is_home(server_url(backend.kind, backend.base_url)) is False:  # TP3
            return "Not used", "info", "Private is on, and this one is outside your home."
        tested = app.router.tested.get(backend.id)
        if app.router.breakers.state(member.id, backend.id) is BreakerState.OPEN:
            return "Not reachable", "warn", "Its last few answers failed; Themi is resting it."
        if tested is None:
            return "Not tested yet", "", ""
        if tested.ok:
            return (
                "Working",
                "good",
                f"Answered in {tested.seconds:g} s." if tested.seconds is not None else "",
            )
        return "Not reachable", "warn", f"Didn't answer: {tested.detail}"

    def backend_chips(backend: Backend) -> list[tuple[str, str]]:
        chips = [("Key saved", "good")] if backend.has_key else []
        # F61c (bug #267): a model the provider said isn't found, skipped until it's changed
        for model in app.services.router.gone_models(backend.id):
            chips.append((f"Not found: {model or 'its default model'}", "warn"))
        return chips

    @router.get("/ai", response_class=HTMLResponse)
    def ai_page(request: Request) -> HTMLResponse:
        session = kit.current(request)
        return kit.with_flash(request, "ai.html", session, **values(session.member))

    def backend_fields(form: dict[str, Any]) -> dict[str, Any]:
        timeout = str(form.get("timeout") or "60")
        try:
            timeout_value = float(timeout)
        except ValueError as exc:
            raise InvalidValue(f"{timeout!r} isn't a number of seconds") from exc
        return {
            "model": str(form.get("model", "")),
            "base_url": str(form.get("base_url", "")) or None,
            "timeout": timeout_value,
            "supports_tools": form.get("supports_tools") == "on",
            "supports_structured": form.get("supports_structured") == "on",
            "supports_audio": form.get("supports_audio") == "on",
            "supports_images": form.get("supports_images") == "on",
            "effort": str(form.get("effort", "")) or None,
        }

    async def check_home(kind: str, base_url: str | None) -> None:
        """TP3: with Private on, a server of one's own has to be at home. A company's that
        was here before can still be renamed or removed; it isn't used."""
        home, url = app.router.home, server_url(kind, base_url)
        if home is not None and url is not None and not await home.check(url):
            raise InvalidValue(
                f"Private is on, so the AI has to be at home, and {url} isn't. A computer on "
                "your home network has an address like http://192.168.1.20:11434/v1."
            )

    def key_from(form: dict[str, Any]) -> Secret | None:
        key = str(form.get("api_key", "")).strip()
        return Secret(key) if key else None

    @router.post("/ai/backends")
    async def add_backend(request: Request) -> Response:
        session, form = await kit.checked(request)
        member = session.member
        try:
            fields = backend_fields(form)
            await check_home(str(form.get("kind", "")), fields["base_url"])
            ai.add_backend(
                member,
                member.id,
                str(form.get("label", "")),
                str(form.get("kind", "")),
                api_key=key_from(form),
                **fields,
            )
        except InvalidValue as exc:
            return kit.page(
                request,
                "ai.html",
                400,
                member=member,
                csrf=session.csrf_token,
                **values(member, error=str(exc)),
            )
        return kit.redirect("/ai", "Added. Pick where to use it below.")

    @router.post("/ai/backends/{backend_id:int}")
    async def update_backend(request: Request, backend_id: int) -> Response:
        session, form = await kit.checked(request)
        member = session.member
        try:
            fields = backend_fields(form)
            await check_home(ai.get_backend(backend_id).kind, fields["base_url"])
            if form.get("remove_key") == "on":
                ai.clear_key(member, backend_id)
            ai.update_backend(
                member,
                backend_id,
                label=str(form.get("label", "")),
                api_key=key_from(form),
                **fields,
            )
        except (InvalidValue, PermissionDenied, NotFound) as exc:
            return kit.page(
                request,
                "ai.html",
                400,
                member=member,
                csrf=session.csrf_token,
                **values(member, error=str(exc)),
            )
        return kit.redirect("/ai", "Saved.")

    @router.post("/ai/backends/{backend_id:int}/remove")
    async def remove_backend(request: Request, backend_id: int) -> Response:
        session, _ = await kit.checked(request)
        try:
            ai.remove_backend(session.member, backend_id)
        except (PermissionDenied, NotFound):
            return kit.redirect("/ai", "That backend isn't one of yours.")
        return kit.redirect("/ai", "Removed.")

    @router.post("/ai/image-cap")
    async def save_image_cap(request: Request) -> Response:
        """BD4a: their own cap on pictures a day (only their own: the session's member)."""
        session, form = await kit.checked(request)
        try:
            cap = int(str(form.get("image_daily_cap", "")))
            if not 0 <= cap <= MAX_IMAGE_CAP:
                raise ValueError(cap)
        except ValueError:
            return kit.redirect("/ai", f"Pictures a day is a number from 0 to {MAX_IMAGE_CAP}.")
        app.store.set_image_cap(session.member.id, cap)
        return kit.redirect("/ai", f"At most {cap} pictures a day.")

    def picture_cap(member_id: int) -> int:
        row = app.db.one("SELECT picture_daily_cap FROM members WHERE id = ?", (member_id,))
        return int(row["picture_daily_cap"]) if row else 0

    @router.post("/ai/picture-cap")
    async def save_picture_cap(request: Request) -> Response:
        """F34gb: their own cap on pictures sent in chat that Themi looks at a day."""
        session, form = await kit.checked(request)
        try:
            cap = int(str(form.get("picture_daily_cap", "")))
            if not 0 <= cap <= MAX_PICTURE_CAP:
                raise ValueError(cap)
        except ValueError:
            return kit.redirect(
                "/ai", f"Pictures looked at a day is a number from 0 to {MAX_PICTURE_CAP}."
            )
        app.store.set_picture_cap(session.member.id, cap)
        return kit.redirect("/ai", f"I'll look at up to {cap} of your pictures a day.")

    @router.post("/ai/chains/{task}")
    async def save_chain(request: Request, task: str) -> Response:
        session, form = await kit.checked(request)
        member = session.member
        try:
            ai_task = AITask(task)
        except ValueError:
            return kit.page(request, "message.html", 404, title="Not found", body="")
        entries = []
        for slot in range(MAX_CHAIN):
            backend = str(form.get(f"backend_{slot}", "")).strip()
            if backend:
                model = str(form.get(f"model_{slot}", "")).strip() or None
                entries.append(RouteEntry(int(backend), model))
        try:
            ai.set_chain(member, member.id, ai_task, entries)
        except (InvalidValue, PermissionDenied) as exc:
            return kit.redirect("/ai", str(exc))
        label = TASK_LABELS.get(ai_task, ai_task.value)
        return kit.redirect("/ai", f"Saved the order for {label.lower()}.")

    @router.post("/ai/backends/{backend_id:int}/test")
    async def test_backend(request: Request, backend_id: int) -> Response:
        """WS8: "Test it" on a service's card: how fast it answered, or that it didn't."""
        session, _ = await kit.checked(request)
        result = await app.router.test_backend(session.member.id, backend_id)
        if result.ok:
            message = f"{result.label} answered in {result.seconds:g} s ({result.model})."
        else:
            message = f"{result.label or 'That service'} didn't answer: {result.detail}"
        if request.headers.get("HX-Request"):
            return kit.page(request, "_test_result.html", ok=result.ok, message=message)
        return kit.redirect(f"/ai#backend-{backend_id}", message)

    @router.post("/ai/fill")
    async def fill_unset(request: Request) -> Response:
        """WS8: the banner's fix: each job with nothing set gets a service that can do it."""
        session, _ = await kit.checked(request)
        member = session.member
        unset = [t for t in TASK_LABELS if shown(t) and not ai.chain(member.id, t)]
        filled = ai.fill_unset(member, member.id, unset)
        left = [t for t in unset if t not in filled]
        if not filled:
            return kit.redirect(
                "/ai", "Add a service first: there's nothing to send those jobs to."
            )
        said = f"Set {len(filled)} job{'s' if len(filled) != 1 else ''}."
        if left:
            names = ", ".join(TASK_LABELS[t] for t in left)
            said += f" These need a model of their own, so pick one below: {names}."
        return kit.redirect("/ai", said)

    @router.post("/ai/test/{task}")
    async def test_connection(request: Request, task: str) -> Response:
        session, form = await kit.checked(request)
        try:
            ai_task = AITask(task)
        except ValueError:
            return kit.page(request, "message.html", 404, title="Not found", body="")
        position = int(str(form.get("position") or 0))
        result = await app.router.test_connection(session.member.id, ai_task, position)
        if result.ok:
            message = f"{result.label} is connected ({result.model})."
        else:
            message = f"{result.label or 'That backend'} didn't answer: {result.detail}"
        if request.headers.get("HX-Request"):
            return kit.page(request, "_test_result.html", ok=result.ok, message=message)
        return kit.redirect("/ai", message)

    return router
