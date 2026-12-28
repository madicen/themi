"""The only way the rest of Themi reaches a model.

    client = router.client_for(member_id, AITask.CONVERSATION)
    response = await client.chat(system, messages, tools)

For each call the router walks the member's chain for that task:

1. Skip a backend whose circuit breaker is open.
2. Build the provider from the member's own settings. Keys never cross
   members: a shared task runs on the backend of the member who owns it, so
   callers pass that member's id.
3. Try it under the retry policy. A backend that can't do the job (no audio,
   no key, bad config, malformed output, a refusal) is skipped to the next.
4. A model without tool support gets the request in JSON action mode.
5. An interactive chat call still out after `hedge_after` seconds is sent once more,
   and whichever answers first is used (P2b: most calls take a second or two, but one
   in seven took over eight, and a second try is usually quick).

If every backend fails, interactive calls raise `AllProvidersFailed` (or the
`RefusalError` itself, if every backend declined), and background calls
raise `Deferred` so the scheduler re-queues the work instead of dropping it.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import random
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, TypeVar

from themi import clock
from themi.ai import json_mode
from themi.ai.adapters import BUILDERS, AdapterConfig, build_provider, server_url
from themi.ai.breaker import BreakerBoard, BreakerState
from themi.ai.errors import (
    AIError,
    CapabilityError,
    ImageCapReached,
    MalformedOutputError,
    PermanentError,
    RefusalError,
    RetriesExhausted,
    RetryableError,
)
from themi.ai.metering import Counted
from themi.ai.provider import DEFAULT_MAX_TOKENS, IMAGE_SIZE, Provider
from themi.ai.retry import DEFAULT_POLICY, OnRetry, RetryPolicy, Sleep, call_with_retry
from themi.ai.settings import AISettingsStore, AITask, ResolvedEntry
from themi.ai.types import (
    PDF,
    CallKind,
    ChatResponse,
    Embeddings,
    ImageBlock,
    ImageReference,
    ImageResult,
    Message,
    StructuredResponse,
    ToolSpec,
    Transcription,
)
from themi.localtime import start_of_local_day, to_utc_iso
from themi.outside import PRIVATE_ON, Home
from themi.usage import UsageBook

T = TypeVar("T")
ProviderFactory = Callable[[AdapterConfig], Provider]


def builders_for(*kinds: str) -> dict[str, ProviderFactory]:
    """CR19: the adapters for these kinds of backend, for an AI provider module."""
    return {kind: BUILDERS[kind] for kind in kinds}


def module_factory(adapters: dict[str, ProviderFactory]) -> ProviderFactory:
    """CR19: build backends with the loaded AI provider modules' adapters only (filled in as
    they install)."""
    return lambda config: build_provider(config, adapters)


Operation = Callable[[Provider], Awaitable[T]]

log = logging.getLogger(__name__)

CONNECTION_TEST_PROMPT = "Reply with the single word OK."
CALLS_KEPT = timedelta(days=7)  # ai_calls history (bug #29)
# P2b, from the week of 2026-10-28: three in four calls took under 1.9 s, one in ten over 14.
HEDGE_AFTER = 5.0
# F61c: a listener for a model found not to exist: (the member whose call it was, the entry).
GoneListener = Callable[[int, ResolvedEntry], Awaitable[None]]
MODEL_GONE = "{}'s model isn't found (skipped until it's changed)"
# The reply (P2a's `replies` row) the calls being made now are for, if any.
current_reply: ContextVar[int | None] = ContextVar("current_reply", default=None)


class CircuitOpenError(AIError):
    """This backend's breaker is open; it's skipped without a request."""


class _ChainFailed(AIError):
    def __init__(self, message: str, errors: Sequence[tuple[str, Exception]]) -> None:
        details = "; ".join(f"{label}: {type(e).__name__}: {e}" for label, e in errors)
        super().__init__(f"{message} ({details})" if errors else message)
        self.errors = list(errors)

    @property
    def needs_setup(self) -> bool:
        """True when nothing was even tried for a transient reason: settings need fixing."""
        return not self.errors or all(
            isinstance(e, PermanentError | CapabilityError) for _, e in self.errors
        )


class AllProvidersFailed(_ChainFailed):
    """Every backend in an interactive chain failed. Tell the person plainly."""


class Deferred(_ChainFailed):
    """Every backend in a background chain failed. Re-queue the work for later."""

    @property
    def retry_after(self) -> float | None:
        hints = [
            e.last_error.retry_after
            for _, e in self.errors
            if isinstance(e, RetriesExhausted) and e.last_error.retry_after is not None
        ]
        return max(hints) if hints else None


_SKIP_TO_NEXT = (
    RetriesExhausted,
    PermanentError,
    CapabilityError,
    MalformedOutputError,
    RefusalError,
    CircuitOpenError,
)


@dataclass(frozen=True)
class ConnectionResult:
    ok: bool
    label: str
    provider: str
    model: str
    detail: str
    seconds: float | None = None  # WS8: how long it took to answer, when it did
    backend_id: int | None = None


class AIRouter:
    def __init__(
        self,
        settings: AISettingsStore,
        *,
        policy: RetryPolicy = DEFAULT_POLICY,
        sleep: Sleep = asyncio.sleep,
        rng: random.Random | None = None,
        breakers: BreakerBoard | None = None,
        factory: ProviderFactory | None = None,
        hedge_after: float | None = HEDGE_AFTER,
        usage: UsageBook | None = None,
    ) -> None:
        self.settings = settings
        self.usage = usage or UsageBook(settings.db)  # UC1: what each call spends
        self.hedge_after = hedge_after
        self.policy = policy
        self.breakers = breakers or BreakerBoard()
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._factory = factory or build_provider
        # F61c (bug #267): told when a backend's model turns out not to exist (a 404).
        self.gone_listeners: list[GoneListener] = []
        self.tested: dict[int, ConnectionResult] = {}  # WS8: each backend's last test, by id
        self.home: Home | None = None  # TP3: set with Private on: only servers at home answer

    def client_for(self, member_id: int, task: AITask) -> TaskClient:
        return TaskClient(self, member_id, AITask(task))

    async def _entries(self, member_id: int, task: AITask) -> list[ResolvedEntry]:
        if self.home is None:
            return self._chain(member_id, task)
        return await self._home_chain(self.home, member_id, task)

    async def _home_chain(self, home: Home, member_id: int, task: AITask) -> list[ResolvedEntry]:
        """TP3: their choices that are at home; with none, the household's own server for what
        a chat model does. A voice note goes only to one that says it hears, and pictures and
        embeddings only where someone chose a model for them."""

        async def at_home(entries: list[ResolvedEntry]) -> list[ResolvedEntry]:
            urls = [server_url(e.config.kind, e.config.base_url) for e in entries]
            await home.learn(*urls)
            return [e for e, url in zip(entries, urls, strict=True) if home.is_home(url)]

        entries = await at_home(self.settings.resolve(member_id, task))
        if entries or task in (AITask.EMBEDDING, AITask.STEP_IMAGE):
            return entries
        servers = await at_home(self.settings.home_servers(member_id))
        if task is AITask.TRANSCRIPTION:
            return [e for e in servers if e.config.supports_audio]
        return servers

    async def can_hear(self, member_id: int) -> bool:
        """TP3: whether anything may write down a voice note of theirs."""
        if self.home is None:
            return True
        return bool(await self._home_chain(self.home, member_id, AITask.TRANSCRIPTION))

    async def can_see(self, member_id: int) -> bool:
        """TP3: whether anything may look at a picture of theirs."""
        if self.home is None:
            return True
        chain = await self._home_chain(self.home, member_id, AITask.CONVERSATION)
        return any(e.config.supports_images for e in chain)

    def _chain(self, member_id: int, task: AITask) -> list[ResolvedEntry]:
        entries = self.settings.resolve(member_id, task)
        if not entries:
            self.settings.ensure_defaults(member_id)
            entries = self.settings.resolve(member_id, task)
        return entries

    async def run(
        self,
        member_id: int,
        task: AITask,
        kind: CallKind,
        operation: Operation[T],
        on_retry: OnRetry | None = None,
        *,
        hedge: bool = False,
    ) -> T:
        errors: list[tuple[str, Exception]] = []
        call = _CallRecord(clock.now())
        if hedge and self.hedge_after is not None:
            operation = self._hedged(operation, self.hedge_after, call)

        async def noted(attempt: int, error: RetryableError, wait: float) -> None:
            call.retries += 1
            call.waited += wait
            call.last_status = error.status
            if on_retry is not None:
                result = on_retry(attempt, error, wait)
                if inspect.isawaitable(result):
                    await result

        for entry in await self._entries(member_id, task):
            if self.is_gone(entry):  # F61c: asked again, it'd be a 404 again
                errors.append((entry.label, PermanentError(MODEL_GONE.format(entry.label))))
                continue
            if not self.breakers.allow(member_id, entry.backend_id):
                errors.append((entry.label, CircuitOpenError("temporarily skipped")))
                continue
            call.backend = entry.label
            try:
                provider = self._counted(entry)
                result = await self._attempt(member_id, entry, provider, operation, kind, noted)
                self._record(member_id, task, kind, call, ok=True)
                return result
            except _SKIP_TO_NEXT as exc:
                if not isinstance(exc, RetriesExhausted | CircuitOpenError):
                    self.breakers.release_probe(member_id, entry.backend_id)
                log.warning(
                    "AI %s for member %s: %s failed (%s), trying the next backend",
                    task.value,
                    member_id,
                    entry.label,
                    type(exc).__name__,
                )
                errors.append((entry.label, exc))
                if isinstance(exc, PermanentError) and exc.status == 404:
                    await self._gone(member_id, entry)
        last = errors[-1][1] if errors else None
        if isinstance(last, RetriesExhausted):
            call.last_status = last.last_error.status or call.last_status
        elif isinstance(last, AIError) and getattr(last, "status", None):
            call.last_status = getattr(last, "status", None)
        self._record(member_id, task, kind, call, ok=False)
        if errors and all(isinstance(e, RefusalError) for _, e in errors):
            raise errors[-1][1]
        failure = Deferred if kind is CallKind.BACKGROUND else AllProvidersFailed
        raise failure(f"no AI backend could handle {task.value}", errors)

    def is_gone(self, entry: ResolvedEntry) -> bool:
        return (
            self.settings.db.one(
                "SELECT 1 FROM ai_models_gone WHERE backend_id = ? AND model = ?",
                (entry.backend_id, entry.config.model or ""),
            )
            is not None
        )

    def gone_models(self, backend_id: int) -> list[str]:
        """F61c: this backend's models found not to exist, for its settings."""
        rows = self.settings.db.query(
            "SELECT model FROM ai_models_gone WHERE backend_id = ? ORDER BY found_at",
            (backend_id,),
        )
        return [r["model"] for r in rows]

    async def _gone(self, member_id: int, entry: ResolvedEntry) -> None:
        """F61c: the model isn't there; skipped from now on, and said once."""
        model = entry.config.model or ""
        added = self.settings.db.update(
            "INSERT OR IGNORE INTO ai_models_gone (backend_id, model, found_at) VALUES (?, ?, ?)",
            (entry.backend_id, model, to_utc_iso(clock.now())),
        )
        if not added:
            return
        log.warning("AI backend %s: model %r isn't found; skipped until it's changed",
                    entry.label, model)  # fmt: skip
        for listener in self.gone_listeners:
            try:
                await listener(member_id, entry)
            except Exception:  # never lose an answer over a note about it
                log.warning("Couldn't say a model is gone", exc_info=True)

    def _counted(self, entry: ResolvedEntry) -> Provider:
        """UC2: the backend's provider, each request it sends counted in the usage book."""
        return Counted(self._factory(entry.config), self.usage, entry.config.kind, entry.backend_id)

    def image_cap(self, member_id: int) -> int:
        row = self.settings.db.one("SELECT image_daily_cap FROM members WHERE id = ?", (member_id,))
        return int(row["image_daily_cap"]) if row else 0

    def images_today(self, member_id: int, task: AITask) -> int:
        family = self.settings.db.one("SELECT timezone FROM family WHERE id = 1")
        midnight = start_of_local_day(clock.now(), family["timezone"] if family else "UTC")
        return int(
            self.settings.db.scalar(
                "SELECT COUNT(*) FROM ai_calls WHERE member_id = ? AND task = ? AND ok = 1 "
                "AND started_at >= ?",
                (member_id, task.value, to_utc_iso(midnight)),
            )
        )

    def _record(
        self, member_id: int, task: AITask, kind: CallKind, call: _CallRecord, *, ok: bool
    ) -> None:
        """Keep a week of calls: how long, how long waiting, how it ended (bug #29)."""
        db = self.settings.db
        now = clock.now()
        try:
            db.execute(
                "INSERT INTO ai_calls (member_id, task, kind, backend, started_at, seconds, "
                "waited, retries, last_status, ok, reply_id, hedge) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    member_id, task.value, kind.value, call.backend, to_utc_iso(call.started),
                    round((now - call.started).total_seconds(), 2), round(call.waited, 2),
                    call.retries, call.last_status, int(ok), current_reply.get(), call.hedge,
                ),
            )  # fmt: skip
            db.execute(  # not a marked reply's, until it's labelled (P4)
                "DELETE FROM ai_calls WHERE started_at < ? AND (reply_id IS NULL OR reply_id "
                "NOT IN (SELECT id FROM replies WHERE marked_at IS NOT NULL "
                "AND labelled_at IS NULL))",
                (to_utc_iso(now - CALLS_KEPT),),
            )
        except sqlite3.Error:  # never lose an answer over a note about it
            log.warning("Couldn't record an AI call", exc_info=True)

    @staticmethod
    def _hedged(operation: Operation[T], after: float, call: _CallRecord) -> Operation[T]:
        """The operation, sent a second time if the first hasn't answered `after` seconds
        in. The first answer wins and the other is cancelled; an error counts only once
        both have failed. `call.hedge` notes it: "first" or "second", whichever answered."""

        async def hedged(provider: Provider) -> T:
            first = asyncio.ensure_future(operation(provider))
            timer = asyncio.ensure_future(clock.sleep(after))
            racing = {first}
            try:
                await asyncio.wait({first, timer}, return_when=asyncio.FIRST_COMPLETED)
                if first.done():
                    return first.result()
                log.info("AI call still out after %.0f s; sending it again", after)
                second = asyncio.ensure_future(operation(provider))
                racing.add(second)
                failed: BaseException | None = None
                while racing:
                    done, racing = await asyncio.wait(racing, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        error = task.exception()
                        if error is None:
                            call.hedge = "second" if task is second else "first"
                            return task.result()
                        failed = error
                assert failed is not None
                call.hedge = "first"
                raise failed
            finally:
                for task in (timer, *racing):
                    task.cancel()

        return hedged

    async def _attempt(
        self,
        member_id: int,
        entry: ResolvedEntry,
        provider: Provider,
        operation: Operation[T],
        kind: CallKind,
        on_retry: OnRetry | None,
    ) -> T:
        async def once() -> T:
            if self.breakers.state(member_id, entry.backend_id) is BreakerState.OPEN:
                raise CircuitOpenError("breaker opened during retries")
            try:
                result = await operation(provider)
            except Exception as exc:
                if isinstance(exc, RetryableError | TimeoutError | ConnectionError):
                    self.breakers.record_failure(member_id, entry.backend_id)
                raise
            self.breakers.record_success(member_id, entry.backend_id)
            return result

        return await call_with_retry(
            once, kind, policy=self.policy, sleep=self._sleep, rng=self._rng, on_retry=on_retry
        )

    async def test_backend(self, member_id: int, backend_id: int) -> ConnectionResult:
        """WS8: try one of a member's backends with its own model (no fallback), timed, and
        keep the result for its card ("Working", "Not reachable")."""
        entry = self.settings.resolve_backend(member_id, backend_id)
        if entry is None:
            return ConnectionResult(False, "", "", "", "that isn't one of your services")
        return await self.test_entry(entry)

    async def test_entry(
        self, entry: ResolvedEntry, *, module_off: bool = False
    ) -> ConnectionResult:
        """TP4: `module_off`: its provider module isn't on yet, and it's tried all the same."""
        backend_id = entry.backend_id
        if self.home is not None:  # TP3
            url = server_url(entry.config.kind, entry.config.base_url)
            if not await self.home.check(url):
                kind, model = entry.config.kind, entry.config.resolved_model
                return ConnectionResult(
                    False, entry.label, kind, model, PRIVATE_ON, backend_id=backend_id
                )
        started = clock.now()
        try:
            provider = build_provider(entry.config) if module_off else self._counted(entry)
            response = await call_with_retry(
                lambda: provider.chat(
                    CONNECTION_TEST_PROMPT, [Message.user("ping")], max_tokens=2000
                ),
                CallKind.INTERACTIVE,
                policy=self.policy,
                sleep=self._sleep,
                rng=self._rng,
            )
        except AIError as exc:
            result = ConnectionResult(
                False, entry.label, entry.config.kind, entry.config.resolved_model, str(exc),
                backend_id=backend_id,
            )  # fmt: skip
        else:
            took = round((clock.now() - started).total_seconds(), 1)
            result = ConnectionResult(
                True, entry.label, response.provider, response.model, "Connected and answering.",
                seconds=took, backend_id=backend_id,
            )  # fmt: skip
        self.tested[backend_id] = result
        return result

    async def test_connection(
        self, member_id: int, task: AITask, position: int = 0
    ) -> ConnectionResult:
        """Try one backend of a member's chain (no fallback), for the website's test button."""
        entries = await self._entries(member_id, AITask(task))
        if not 0 <= position < len(entries):
            return ConnectionResult(False, "", "", "", "there's no backend at that position")
        entry = entries[position]
        model = entry.config.resolved_model
        try:
            provider = self._counted(entry)
            if task is AITask.TRANSCRIPTION and not provider.capabilities.audio:
                raise CapabilityError(f"{provider.name} can't transcribe voice notes")
            response = await call_with_retry(
                lambda: provider.chat(
                    CONNECTION_TEST_PROMPT, [Message.user("ping")], max_tokens=2000
                ),
                CallKind.INTERACTIVE,
                policy=self.policy,
                sleep=self._sleep,
                rng=self._rng,
            )
        except AIError as exc:
            return ConnectionResult(False, entry.label, entry.config.kind, model, str(exc))
        return ConnectionResult(
            True, entry.label, response.provider, response.model, "Connected and answering."
        )


@dataclass
class _CallRecord:
    started: datetime
    backend: str = ""
    retries: int = 0
    waited: float = 0.0
    last_status: int | None = None
    hedge: str | None = None  # P2b: sent twice, and which one answered


class TaskClient:
    """A member's view of one AI task. Mirrors the Provider operations."""

    def __init__(self, router: AIRouter, member_id: int, task: AITask) -> None:
        self._router = router
        self.member_id = member_id
        self.task = task

    async def chat(
        self,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec] = (),
        *,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        kind: CallKind = CallKind.INTERACTIVE,
        on_retry: OnRetry | None = None,
    ) -> ChatResponse:
        pictures = any(m.images for m in messages)
        pdfs = any(m.pdfs for m in messages)

        async def operation(provider: Provider) -> ChatResponse:
            if pictures and not provider.capabilities.images:  # F34g: the next backend may
                raise CapabilityError(f"{provider.name} can't see pictures")
            if pdfs and not provider.capabilities.pdfs:  # F29hb
                raise CapabilityError(f"{provider.name} can't read PDFs")
            if tools and not provider.capabilities.tools:
                if not provider.capabilities.structured:
                    raise CapabilityError(f"{provider.name} supports neither tools nor JSON")

                async def structured(
                    system_: str, prompt: str, schema: dict[str, Any]
                ) -> dict[str, Any]:
                    result = await provider.structured(
                        system_, prompt, schema, max_tokens=max_tokens, kind=kind
                    )
                    return result.data

                return await json_mode.chat(
                    structured,
                    system,
                    messages,
                    tools,
                    provider=provider.name,
                    model=provider.model,
                )
            return await provider.chat(system, messages, tools, max_tokens=max_tokens, kind=kind)

        return await self._router.run(
            self.member_id,
            self.task,
            kind,
            operation,
            on_retry,
            hedge=kind is CallKind.INTERACTIVE,
        )

    async def structured(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        *,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        kind: CallKind = CallKind.BACKGROUND,
        on_retry: OnRetry | None = None,
        images: Sequence[ImageBlock] = (),
    ) -> StructuredResponse:
        """`images` (F34m): pictures it reads with the prompt; a backend that can't see
        them is skipped for this call."""

        async def operation(provider: Provider) -> StructuredResponse:
            if not provider.capabilities.structured:
                raise CapabilityError(f"{provider.name} can't return structured output")
            if not images:
                return await provider.structured(
                    system, prompt, schema, max_tokens=max_tokens, kind=kind
                )
            if not provider.capabilities.images:
                raise CapabilityError(f"{provider.name} can't see pictures")
            if any(i.mime_type == PDF for i in images) and not provider.capabilities.pdfs:
                raise CapabilityError(f"{provider.name} can't read PDFs")  # F29hb
            return await provider.structured(
                system, prompt, schema, max_tokens=max_tokens, kind=kind, images=images
            )

        return await self._router.run(self.member_id, self.task, kind, operation, on_retry)

    async def transcribe(
        self,
        audio: bytes,
        mime_type: str,
        *,
        kind: CallKind = CallKind.INTERACTIVE,
        names: Sequence[str] = (),
        on_retry: OnRetry | None = None,
    ) -> Transcription:
        """`names`: the people, places and things they may say, spelt their way (F101m)."""

        async def operation(provider: Provider) -> Transcription:
            if not provider.capabilities.audio:
                raise CapabilityError(f"{provider.name} can't transcribe audio")
            return await provider.transcribe(audio, mime_type, kind=kind, names=names)

        return await self._router.run(self.member_id, self.task, kind, operation, on_retry)

    async def image(
        self,
        prompt: str,
        size: str = IMAGE_SIZE,
        *,
        kind: CallKind = CallKind.BACKGROUND,
        on_retry: OnRetry | None = None,
        references: Sequence[ImageReference] = (),
    ) -> ImageResult:
        """A picture (BD4a), under the person's daily cap: past it, `ImageCapReached` and
        no model is asked. Counted from today's successful calls in `ai_calls`. `references`:
        pictures to keep to (BD4c), for the models that take them."""
        cap = self._router.image_cap(self.member_id)
        if self._router.images_today(self.member_id, self.task) >= cap:
            raise ImageCapReached(cap)

        async def operation(provider: Provider) -> ImageResult:
            return await provider.image(prompt, size, kind=kind, references=references)

        return await self._router.run(self.member_id, self.task, kind, operation, on_retry)

    async def embed(
        self,
        texts: Sequence[str],
        *,
        kind: CallKind = CallKind.INTERACTIVE,
        on_retry: OnRetry | None = None,
    ) -> Embeddings:
        async def operation(provider: Provider) -> Embeddings:
            return await provider.embed(texts, kind=kind)

        return await self._router.run(self.member_id, self.task, kind, operation, on_retry)
