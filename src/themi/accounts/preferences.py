"""CR7a: a member's settings that belong to one module.

A module declares a model of its preferences, with defaults and checks:

    class BreaksPreferences(Preferences):
        module: ClassVar[str] = "breaks"
        break_extend_minutes: int = setting(15, "Offer this much more when a break is up")

        @field_validator("break_extend_minutes")
        @classmethod
        def _extend(cls, value: int) -> int: ...

and reads and saves them through the account store:

    prefs = store.preferences(member.id, BreaksPreferences)
    store.save_preferences(actor, member.id, BreaksPreferences, break_extend_minutes=25)

`setting` (themi.accounts.setting) gives it its words; the Settings page and the module's own
page are both drawn from the model (ST1).

A preference the member never set is the model's default. A check's ValueError comes back
as InvalidValue with its words, as the member settings' checks do.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from themi.accounts.setting import SettingsModel

if TYPE_CHECKING:
    from themi.accounts.models import Member


class Preferences(SettingsModel):
    @classmethod
    def on_form(cls, services: Any, member: Member) -> set[str] | None:
        """The fields this member is offered (None: all of them). One left off isn't shown
        on any page, or saved from one."""
        return None
