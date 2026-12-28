"""MP5, ST1: a module's household settings and preferences as form inputs, drawn from its
model. The Settings page and the module's own page both use these, so a setting looks the
same and has the same words on each.

How a field shows: a bool is a checkbox; an int a whole number (`*_cents` as money); a
float a number; a time a time picker; a tuple of words one per line; a `Literal`, or a field
with `choices`, a dropdown; the rest text. `themi.accounts.setting.setting` gives the words
and the rest (its unit, its range, a slider). VA11: a field `edited_on` another page shows a
link to it, and saving leaves it alone.
"""

from __future__ import annotations

import types
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from datetime import time
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel

from themi import region
from themi.accounts import InvalidValue
from themi.accounts.setting import extra_of
from themi.accounts.setup import parse_money_to_cents

Kind = Literal[
    "bool", "number", "decimal", "money", "range", "time", "lines", "choice", "text", "elsewhere"
]


@dataclass(frozen=True)
class Input:
    name: str
    label: str
    kind: Kind
    value: Any  # as the form shows it: "12.50", "07:15", "a\nb", True
    hint: str = ""
    choices: tuple[tuple[str, str], ...] = ()  # (value, what it's called)
    optional: bool = False  # blank means off (an optional time)
    edited_on: str = ""  # VA11: "elsewhere": the page that edits it
    unit: str = ""
    low: Any = None
    high: Any = None
    step: Any = None

    @property
    def said(self) -> str:
        """Its value in words, for a closed row."""
        if self.kind == "bool":
            return "On" if self.value else "Off"
        if self.kind == "elsewhere":
            return f"{self.value} item{'s' if self.value != 1 else ''}"
        if self.kind == "choice":
            return str(dict(self.choices).get(self.value, self.value))
        if self.kind == "lines":
            lines = self.value.splitlines()
            return ", ".join(lines[:2]) + (f" and {len(lines) - 2} more" if lines[2:] else "")
        return f"{self.value} {self.unit}".strip()


def edited_on(info: Any) -> str:
    return str(extra_of(info).get("edited_on", ""))


def _bare(annotation: Any) -> tuple[Any, bool]:
    """The annotation without `| None`, and whether None was allowed."""
    if get_origin(annotation) in (Union, types.UnionType):
        args = [a for a in get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return args[0], True
    return annotation, False


def _kind(name: str, info: Any) -> tuple[Kind, tuple[tuple[str, str], ...]]:
    annotation, _ = _bare(info.annotation)
    extra = extra_of(info)
    if choices := extra.get("choices"):
        return "choice", tuple((str(value), words) for value, words in choices.items())
    if widget := extra.get("widget"):
        return widget, ()
    if annotation is bool:
        return "bool", ()
    if annotation is int:
        return ("money" if name.endswith("_cents") else "number"), ()
    if annotation is float:
        return "decimal", ()
    if annotation is time:
        return "time", ()
    if get_origin(annotation) is tuple:
        return "lines", ()
    if get_origin(annotation) is Literal:
        return "choice", tuple((str(a), str(a)) for a in get_args(annotation))
    return "text", ()


def _limits(info: Any) -> tuple[Any, Any]:
    """The range a form allows: `low` and `high`, else the field's own ge and le."""
    extra = extra_of(info)
    low, high = extra.get("low"), extra.get("high")
    for rule in info.metadata:
        low = getattr(rule, "ge", None) if low is None else low
        high = getattr(rule, "le", None) if high is None else high
    return low, high


def label_of(name: str) -> str:
    words = name.removesuffix("_cents").replace("_", " ").strip()
    return (
        words[:1].upper()
        + words[1:]
        + (f" ({region.sign().strip()})" if name.endswith("_cents") else "")
    )


def inputs(
    model: type[BaseModel],
    current: BaseModel,
    shown: Collection[str] | None,
    typed: Mapping[str, Any] | None = None,
) -> list[Input]:
    """The inputs for `shown` (None: every field). `typed`: a form that wasn't saved, whose
    values show in place of the current ones, so nothing has to be typed again."""
    out = []
    for name, info in model.model_fields.items():
        if shown is not None and name not in shown:
            continue
        _, optional = _bare(info.annotation)
        kind, choices = _kind(name, info)
        value = getattr(current, name)
        if page := edited_on(info):
            count = len(value) if isinstance(value, tuple) else 0
            label = info.title or label_of(name)
            out.append(Input(name, label, "elsewhere", count, info.description or "",
                             edited_on=page))  # fmt: skip
            continue
        if kind == "money":
            shown_value: Any = region.figure(value)
        elif kind == "time":
            shown_value = value.strftime("%H:%M") if isinstance(value, time) else (value or "")
        elif kind == "lines":
            shown_value = "\n".join(str(v) for v in value)
        elif kind == "bool":
            shown_value = bool(value)
        else:
            shown_value = "" if value is None else str(value)
        low, high = _limits(info)
        field = Input(
            name,
            (info.title or label_of(name)).replace("($)", f"({region.sign().strip()})"),
            kind,
            shown_value,
            info.description or "",
            choices,
            optional,
            unit=str(extra_of(info).get("unit", "")),
            low=low,
            high=high,
            step=extra_of(info).get("step"),
        )
        if typed is not None:
            said = typed.get(name)
            if kind == "bool":
                field = replace(field, value=said == "on")
            elif said is not None:
                field = replace(field, value=str(said).replace("\r\n", "\n"))
        out.append(field)
    return out


def parse(
    model: type[BaseModel], form: Mapping[str, Any], shown: Collection[str] | None
) -> dict[str, Any]:
    """The changes a form makes to `shown`, for `save_preferences` / `save_household`. A
    checkbox left unticked is False; an empty number is left as it was; an empty optional
    time is off. `shown` must be what the form really had: a checkbox it didn't have would
    be read as unticked."""
    values: dict[str, Any] = {}
    for name, info in model.model_fields.items():
        if (shown is not None and name not in shown) or edited_on(info):
            continue
        annotation, optional = _bare(info.annotation)
        kind, _ = _kind(name, info)
        raw = form.get(name)
        if kind == "bool":
            values[name] = raw == "on"
            continue
        if raw is None:
            continue
        text = str(raw).strip()
        if kind == "money":
            values[name] = parse_money_to_cents(text) if text else None
        elif annotation is int:  # a number, a slider, or a choice of numbers
            values[name] = _number(text, int)
        elif kind == "decimal":
            values[name] = _number(text, float)
        elif kind == "lines":
            values[name] = tuple(line.strip() for line in text.splitlines() if line.strip())
        elif kind == "time" and not text:
            values[name] = "" if optional else None  # "" turns an optional time off
        else:
            values[name] = text
    return values


def _number(text: str, cast: type[int] | type[float]) -> int | float | None:
    if not text:
        return None
    try:
        return cast(text)
    except ValueError as exc:
        what = "a whole number" if cast is int else "a number"
        raise InvalidValue(f"{text!r} isn't {what}") from exc
