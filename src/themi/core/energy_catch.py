"""The energy remarks backstop (S1), run after the tool agent's turn (EM1; CV8 retired the
sidecar that shared it).

After a turn, a remark the model didn't record but the message plainly has is recorded here
(the person's switch still decides; see `themi.energy.remarks`). `mark` is the highest
`energy_signals` id before the turn: anything the turn recorded since counts, so a remark is
never counted twice.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from themi.accounts import Member
from themi.core import partner
from themi.energy.remarks import energy_remark

if TYPE_CHECKING:
    from themi.core.services import Services


def energy_mark(services: Services) -> int:
    """The latest energy signal's id, taken before a turn."""
    return int(services.store.db.scalar("SELECT COALESCE(MAX(id), 0) FROM energy_signals"))


def recorded_since(services: Services, member: Member, mark: int) -> bool:
    return bool(
        services.store.db.scalar(
            "SELECT COUNT(*) FROM energy_signals WHERE id > ? AND member_id = ? "
            "AND source IN ('text_note', 'day_level')",
            (mark, member.id),
        )
    )  # a sick state comes with its own small text_note, so it counts here too


def catch_energy(services: Services, member: Member, text: str, mark: int) -> None:
    """Record the clearest remark in `text` if nothing was recorded since `mark`."""
    if recorded_since(services, member, mark):
        return
    remark = energy_remark(text)
    members = services.store.list_members()
    if remark is None:
        return
    beside = partner.around(services.store, member)
    if partner.about_partner_at(text, remark.at, member, members, beside):
        return
    if remark.source in ("sick", "better"):  # EM2a: a state, with a small drain for sick
        from themi.core.starter_tools import unwell

        unwell(services, member, remark.source == "better", f"said: {remark.words}")
        return
    services.energy.record(member, remark.source, remark.value, f"said: {remark.words}")
