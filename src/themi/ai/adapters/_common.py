"""Helpers shared by the adapters."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from themi.ai.errors import MalformedOutputError
from themi.ai.name_sounds import alikes

TRANSCRIBE_PROMPT = (
    "Transcribe this voice note exactly as spoken. Reply with only the transcript, "
    "no commentary. If nothing intelligible is said, reply with an empty string."
)

# F101m (Michael, 2026-12-16: "Themi always decides that my wife Erin is Aaron")
NAMES_PROMPT = (
    "This household's names are: {names}. Names are easily misheard as more common ones that "
    "sound alike{example}. Before you answer, check every person's name you wrote: if it sounds "
    "like a name in the list, write the one in the list, wherever it is in the sentence. Never "
    "add a name that isn't said."
)


def transcribe_prompt(names: Sequence[str] = ()) -> str:
    if not names:
        return TRANSCRIBE_PROMPT
    taken = [f'"{name}" as "{alike[0]}"' for name in names if (alike := alikes(name))]
    example = f" ({', '.join(taken)})" if taken else ""
    hint = NAMES_PROMPT.format(names=", ".join(names), example=example)
    return f"{TRANSCRIBE_PROMPT}\n\n{hint}"


def transport_exceptions() -> tuple[type[BaseException], ...]:
    """Timeout and connection exception types from whichever HTTP clients are installed.

    The Anthropic SDK runs on httpx2, and google-genai on httpx, or on aiohttp whenever that's
    installed (the OurGroceries extra brings it). aiohttp's timeouts surface as the built-in
    TimeoutError, so that's always included.
    """
    found: list[type[BaseException]] = [TimeoutError]
    # Imported by name: none of these is a dependency of Themi's own (CI lacks aiohttp).
    clients = {
        "aiohttp": ("ClientError",),
        "httpx": ("TimeoutException", "TransportError"),
        "httpx2": ("TimeoutException", "TransportError"),
    }
    for module_name, attrs in clients.items():
        try:
            module = __import__(module_name)
        except ImportError:
            continue
        for attr in attrs:
            exc = getattr(module, attr, None)
            if isinstance(exc, type) and issubclass(exc, BaseException):
                found.append(exc)
    return tuple(found)


def parse_json_object(text: str, provider: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise MalformedOutputError(f"{provider} returned text that isn't JSON") from exc
    if not isinstance(data, dict):
        raise MalformedOutputError(f"{provider} returned JSON that isn't an object")
    return data
