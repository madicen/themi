"""CH4: every trust-tier category says whether its card may be answered on a screen others in
the house can see, and what sends email, spends money or calls someone never is."""

from __future__ import annotations

from themi.config import available_modules
from themi.web.action_rows import CORE_ACTIONS

NEVER = {
    "calendar_from_email", "chore_step_up", "doordash_order", "email_archive_noise",
    "email_forward", "email_reply", "expense_sheet_sync", "habit_trial", "new_year_side",
    "safeway_cart",
    "santa_side", "slack_status", "vendor_call",
}  # fmt: skip


def test_every_category_says() -> None:
    for name, module in available_modules().items():
        said = [*module.on_shared_screens, *module.own_screen_only]
        assert sorted(said) == sorted(module.actions), (
            f"{name}: name each of its `actions` once, in on_shared_screens or own_screen_only"
        )


def test_two_modules_with_one_category_agree() -> None:
    modules = available_modules().values()
    shared = {c for m in modules for c in m.on_shared_screens}
    own = {c for m in modules for c in m.own_screen_only} | set(CORE_ACTIONS)
    assert not shared & own


def test_these_never_are() -> None:
    shared = {c for m in available_modules().values() for c in m.on_shared_screens}
    assert not shared & NEVER
