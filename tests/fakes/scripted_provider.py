"""A fake AI provider that plays back scripted responses and records requests.

    provider = ScriptedProvider()
    provider.fail(2, status=503)                       # next two chat calls fail
    provider.queue_tool_call("remember_fact", {"fact": "vet is on Tuesdays"})
    provider.queue_text("Got it.")
    ...
    assert "vet" in provider.requests[-1].messages[-1].text

Each operation (chat, structured, transcribe, embed) has its own queue. Running out
of scripted responses fails the test loudly rather than inventing an answer, except
`embed`, which falls back to `embed_with` (a text-to-vector function, such as
`tests.fakes.embedder.TopicEmbedder`) when one is set, and `structured`, which falls back to
`structured_with` (system text to an answer, or None to fail as before) when one is set.
F101g: every recipe cooked asks which lines each step uses. A test that isn't about that
scripts no answer, and gets one with no steps in it, so the rule's lines show (`_links_unasked`).
`take(seconds)` makes the next chat call take that long on the frozen clock.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from itertools import count
from typing import Any, Literal

from themi import clock
from themi.ai.errors import CapabilityError, RefusalError, RetryableError, error_for_status
from themi.ai.provider import DEFAULT_MAX_TOKENS, IMAGE_SIZE, Capabilities
from themi.ai.types import (
    CallKind,
    ChatResponse,
    Embeddings,
    ImageBlock,
    ImageReference,
    ImageResult,
    Message,
    StopReason,
    StructuredResponse,
    TextBlock,
    ToolCall,
    ToolSpec,
    Transcription,
    Usage,
)

Operation = Literal["chat", "structured", "transcribe", "embed", "image"]
# BD4a: a 1x1 PNG, what an image call gives unless something else is queued.
TINY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201fd4fa3b10000000049454e44ae426082"
)


@dataclass
class RecordedRequest:
    op: Operation
    kind: CallKind
    system: str = ""
    messages: tuple[Message, ...] = ()
    tools: tuple[ToolSpec, ...] = ()
    prompt: str = ""
    schema: dict[str, Any] | None = None
    audio: bytes = b""
    mime_type: str = ""
    max_tokens: int = DEFAULT_MAX_TOKENS
    texts: tuple[str, ...] = ()
    images: tuple[ImageBlock, ...] = ()  # F34m: pictures sent with a structured call
    references: tuple[ImageReference, ...] = ()  # BD4c: pictures an image call keeps to
    names: tuple[str, ...] = ()  # F101m: the names a transcription is told to listen for

    @property
    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]


@dataclass
class ScriptedProvider:
    name: str = "scripted"
    model: str = "scripted-1"
    capabilities: Capabilities = field(
        default_factory=lambda: Capabilities(audio=True, images=True, pdfs=True)
    )
    requests: list[RecordedRequest] = field(default_factory=list)
    embed_with: Callable[[str], Sequence[float]] | None = None
    structured_with: Callable[[str], dict[str, Any] | None] | None = None

    def __post_init__(self) -> None:
        self._queues: dict[Operation, deque[object]] = {
            "chat": deque(),
            "structured": deque(),
            "transcribe": deque(),
            "embed": deque(),
            "image": deque(),
        }
        self._ids = count(1)
        self._takes: deque[float] = deque()

    # ----- scripting ----------------------------------------------------------

    def queue_text(self, text: str) -> ScriptedProvider:
        self._push("chat", self._chat(Message("assistant", (TextBlock(text),)), StopReason.END))
        return self

    def queue_tool_call(
        self, name: str, arguments: dict[str, Any], *, text: str = "", call_id: str | None = None
    ) -> ScriptedProvider:
        return self.queue_tool_calls([(name, arguments, call_id)], text=text)

    def queue_tool_calls(
        self, calls: Sequence[tuple[str, dict[str, Any], str | None]], *, text: str = ""
    ) -> ScriptedProvider:
        blocks: list[TextBlock | ToolCall] = [TextBlock(text)] if text else []
        for name, arguments, call_id in calls:
            blocks.append(ToolCall(call_id or f"call_{next(self._ids)}", name, arguments))
        self._push("chat", self._chat(Message("assistant", tuple(blocks)), StopReason.TOOL_USE))
        return self

    def queue_structured(self, data: dict[str, Any]) -> ScriptedProvider:
        self._push("structured", StructuredResponse(data, self.name, self.model, Usage(10, 10)))
        return self

    def queue_transcription(self, text: str) -> ScriptedProvider:
        self._push("transcribe", Transcription(text, self.name, self.model))
        return self

    def queue_error(self, error: Exception, op: Operation = "chat") -> ScriptedProvider:
        self._push(op, error)
        return self

    def fail(
        self,
        times: int,
        *,
        status: int = 503,
        retry_after: float | None = None,
        op: Operation = "chat",
    ) -> ScriptedProvider:
        """Queue `times` failures with an HTTP-style status (retryable or not)."""
        for _ in range(times):
            error = error_for_status(status, f"scripted {status}", retry_after)
            if isinstance(error, RetryableError):
                error.retry_after = retry_after
            self._push(op, error)
        return self

    def queue_refusal(
        self, category: str | None = None, op: Operation = "chat"
    ) -> ScriptedProvider:
        return self.queue_error(RefusalError(category=category), op)

    def take(self, seconds: float) -> ScriptedProvider:
        """The next chat or embed call moves the frozen clock on by `seconds`, a second at a time,
        letting other tasks run in between, before it answers."""
        self._takes.append(seconds)
        return self

    def drop(self, op: Operation = "chat") -> ScriptedProvider:
        """Forget what's still queued: a closing line a turn ended without (P2b)."""
        self._queues[op].clear()
        return self

    def pending(self, op: Operation = "chat") -> int:
        return len(self._queues[op])

    @property
    def last_request(self) -> RecordedRequest:
        assert self.requests, "ScriptedProvider has not been called yet"
        return self.requests[-1]

    # ----- Provider interface -------------------------------------------------

    async def chat(
        self,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec] = (),
        *,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        kind: CallKind = CallKind.INTERACTIVE,
    ) -> ChatResponse:
        self.requests.append(
            RecordedRequest(
                "chat",
                kind,
                system=system,
                messages=tuple(messages),
                tools=tuple(tools),
                max_tokens=max_tokens,
            )
        )
        if self._takes:
            await _pass(self._takes.popleft())
        result = self._pop("chat")
        assert isinstance(result, ChatResponse)
        return result

    async def structured(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        *,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        kind: CallKind = CallKind.BACKGROUND,
        images: Sequence[ImageBlock] = (),
    ) -> StructuredResponse:
        self.requests.append(
            RecordedRequest(
                "structured",
                kind,
                system=system,
                prompt=prompt,
                schema=schema,
                max_tokens=max_tokens,
                images=tuple(images),
            )
        )
        if self._links_unasked(system):
            self.requests.pop()
            return StructuredResponse({"steps": []}, self.name, self.model, Usage(0, 0))
        if not self._queues["structured"] and self.structured_with is not None:
            data = self.structured_with(system)
            if data is not None:
                return StructuredResponse(data, self.name, self.model, Usage(10, 10))
        result = self._pop("structured")
        assert isinstance(result, StructuredResponse)
        return result

    def _links_unasked(self, system: str) -> bool:
        """It's the step links' call, and what's next in the queue isn't an answer to it (nor
        an error scripted for it)."""
        from themi_home.cooking_links import LINKS_SYSTEM

        if system != LINKS_SYSTEM:
            return False
        head = next(iter(self._queues["structured"]), None)
        if isinstance(head, StructuredResponse):
            steps = head.data.get("steps")
            return not (isinstance(steps, list) and all("lines" in s for s in steps))
        if head is not None:
            return False
        return self.structured_with is None or self.structured_with(system) is None

    async def transcribe(
        self,
        audio: bytes,
        mime_type: str,
        *,
        kind: CallKind = CallKind.INTERACTIVE,
        names: Sequence[str] = (),
    ) -> Transcription:
        self.requests.append(
            RecordedRequest(
                "transcribe", kind, audio=audio, mime_type=mime_type, names=tuple(names)
            )
        )
        result = self._pop("transcribe")
        assert isinstance(result, Transcription)
        return result

    async def embed(
        self, texts: Sequence[str], *, kind: CallKind = CallKind.INTERACTIVE
    ) -> Embeddings:
        self.requests.append(RecordedRequest("embed", kind, texts=tuple(texts)))
        if self._takes:
            await _pass(self._takes.popleft())
        if self._queues["embed"]:
            result = self._pop("embed")
            assert isinstance(result, Embeddings)
            return result
        if self.embed_with is None:
            raise CapabilityError(f"{self.name} has no embeddings scripted")
        vectors = tuple(tuple(self.embed_with(t)) for t in texts)
        return Embeddings(vectors, self.name, self.model)

    def queue_image(self, data: bytes = TINY_PNG) -> ScriptedProvider:
        self._push("image", ImageResult(data, "image/png", self.name, self.model))
        return self

    async def image(
        self,
        prompt: str,
        size: str = IMAGE_SIZE,
        *,
        kind: CallKind = CallKind.BACKGROUND,
        references: Sequence[ImageReference] = (),
    ) -> ImageResult:
        """A queued picture or error, else TINY_PNG: pictures are background work that
        tests don't usually script one by one."""
        self.requests.append(
            RecordedRequest("image", kind, prompt=prompt, references=tuple(references))
        )
        if self._queues["image"]:
            result = self._pop("image")
            assert isinstance(result, ImageResult)
            return result
        return ImageResult(TINY_PNG, "image/png", self.name, self.model)

    # ----- internals ----------------------------------------------------------

    def _chat(self, message: Message, stop: StopReason) -> ChatResponse:
        return ChatResponse(message, stop, self.name, self.model, Usage(10, 10))

    def _push(self, op: Operation, item: object) -> None:
        self._queues[op].append(item)

    def _pop(self, op: Operation) -> object:
        queue = self._queues[op]
        if not queue:
            raise AssertionError(f"ScriptedProvider: no scripted {op} response left")
        item = queue.popleft()
        if isinstance(item, Exception):
            raise item
        return item


async def _pass(seconds: float) -> None:
    whole, rest = divmod(seconds, 1)
    for step in [1.0] * int(whole) + ([rest] if rest else []):
        for _ in range(20):  # let a waiting task notice, and finish what it starts
            await asyncio.sleep(0)
        clock.advance(timedelta(seconds=step))  # the answer comes the moment the time is up
