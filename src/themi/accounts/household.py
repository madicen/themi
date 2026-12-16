"""CR7c: the household's settings that belong to one module (the takeout budget is
spending's, the staples are the pantry's). Kept in `household_settings`, one row per
setting, the value as JSON; an admin changes them. The family's own fields (its name,
timezone, who does which kind of task) stay on `Family`.

    class SpendingSettings(HouseholdSettings):
        module: ClassVar[str] = "spending"
        takeout_budget_cents: int = setting(0, "Takeout budget")

    store.household(SpendingSettings).takeout_budget_cents
    store.save_household(admin, SpendingSettings, takeout_budget_cents=300_00)
"""

from __future__ import annotations

from themi.accounts.setting import SettingsModel


class HouseholdSettings(SettingsModel):
    """The household's settings for one module; shown to admins on Settings, under
    Household, and on the module's own page (ST1)."""
