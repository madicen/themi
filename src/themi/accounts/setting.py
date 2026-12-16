"""ST1: how a module describes a setting, once, for every page that shows it.

    class BreaksPreferences(Preferences):
        module: ClassVar[str] = "breaks"
        row_title: ClassVar[str] = "Breaks"
        break_extend_minutes: int = setting(
            15, "Offer this much more when a break is up", unit="minutes", low=5, high=120
        )

A module names its model (`Module.preferences`, each person's; `Module.household`, the
household's) and that's all: its own page under Modules and the Settings page are both
drawn from it, so a setting is always on both. Nothing is registered by hand, and a
setting can't be left off one of them.

On the Settings page each model has a row, under its module's group. Groups with little to
set share a heading (`ModuleGroup.heading`), so a heading seldom has just one row. A setting
that belongs with another row's names it (`row="day-summary"`), and goes there while that row
is on the page; without it, it's on its own model's row.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field


@dataclass(frozen=True)
class PageHeading:
    """A heading on the Settings page or the More page: one group's own, or one several
    groups share."""

    title: str
    order: int  # place on the page, smallest first


class SettingsModel(BaseModel):
    """What `Preferences` and `HouseholdSettings` share: a module's settings as a row."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    module: ClassVar[str] = ""
    # The model's row on the Settings page: its id (the module's name if empty), its title
    # (the module's if empty), a line above its settings, and its place in its group.
    row: ClassVar[str] = ""
    row_title: ClassVar[str] = ""
    row_intro: ClassVar[str] = ""
    row_order: ClassVar[int] = 50
    # The heading its row is under, when that isn't its module's group's
    row_heading: ClassVar[PageHeading | None] = None

    def said(self) -> str:
        """What's set now, in a few words, for the row while it's closed. Empty: the page
        says its first setting."""
        return ""


def setting(
    default: Any,
    title: str,
    hint: str = "",
    *,
    choices: Mapping[Any, str] | None = None,
    unit: str = "",
    low: int | None = None,
    high: int | None = None,
    step: int | None = None,
    widget: str = "",
    row: str = "",
    edited_on: str = "",
    **constraints: Any,
) -> Any:
    """A setting with its words. `choices`: each value and what it's called (a dropdown).
    `unit`: after a number. `low`, `high`, `step`: what the form allows (the model's own
    checks still decide). `widget`: "time" or "range", where the type doesn't say it.
    `row`: the Settings row it belongs on, when that isn't its own model's. `edited_on`:
    the page with an editor of its own for it (VA11). The rest goes to pydantic's Field."""
    extra = {
        "choices": dict(choices) if choices else None,
        "unit": unit,
        "low": low,
        "high": high,
        "step": step,
        "widget": widget,
        "row": row,
        "edited_on": edited_on,
    }
    return Field(
        default,
        title=title,
        description=hint or None,
        json_schema_extra={k: v for k, v in extra.items() if v not in (None, "")},
        **constraints,
    )


def extra_of(info: Any) -> dict[str, Any]:
    extra = info.json_schema_extra
    return extra if isinstance(extra, dict) else {}


def words_for(model: type[BaseModel], name: str, value: Any) -> str:
    """What a choice's value is called on the pages ("Just me")."""
    choices = extra_of(model.model_fields[name]).get("choices") or {}
    return str(choices.get(value, value))
