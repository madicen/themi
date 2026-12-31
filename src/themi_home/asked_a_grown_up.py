"""What a child asks at the wall that Themi leaves for her guardians: the one answer she gets,
and the message to each of them. Santa's question (SN6) and midnight's (NY7) both go this way.
Her words are in that message and nowhere else."""

from __future__ import annotations

from collections.abc import Sequence

from themi.accounts import Child, Member

MAX_SAID = 200


def left_for(guardians: Sequence[Member]) -> str:
    if not guardians:
        return "Good question, and one for your grown-ups."
    names = [g.name for g in guardians]
    whom = f"{', '.join(names[:-1])} or {names[-1]}" if len(names) > 1 else names[0]
    return f"Good question, and one for {whom}. I'll let them know you asked."


def told(child: Child, guardian: Member, guardians: Sequence[Member], when: str, words: str) -> str:
    """What `guardian` reads: `when` she asked and her `words`."""
    left = " and ".join(["you", *(g.name for g in guardians if g.id != guardian.id)])
    return (
        f"{child.called} asked me something at the wall, and I left it for {left}.\n"
        f"{when}: \u201c{words[:MAX_SAID]}\u201d\nI said: \u201c{left_for(guardians)}\u201d\n"
        f"I told {child.spoken('her')} neither yes nor no."
    )
