"""KS9 (Children: School Age Plan): "What does Themi know about me?"

Asked at the wall, a short spoken answer by kind, from the children's registry
(`Children.kept_about`: each children's module names what it keeps about her in plain
words), never the records themselves: "your jobs", not what they are. KT1's privacy page
reads the same registry.
"""

from __future__ import annotations

import re

from themi.accounts import Child
from themi_home.school import SchoolJobs

ASK = re.compile(
    r"what (?:do|does) (?:you|themi) (?:know|keep|remember|have) (?:about|on) me|"
    r"what (?:do|does) (?:you|themi) know|what'?s kept about me|what do you keep"
)


def spoken_list(kinds: list[str]) -> str:
    if len(kinds) <= 1:
        return "".join(kinds)
    return f"{', '.join(kinds[:-1])} and {kinds[-1]}"


class KnowsAboutMe:
    """KS9: her talk intent."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs

    def kinds(self, child: Child) -> list[str]:
        return [words for _, words in self.jobs.children.kept_about(child)]

    def intent(self, child: Child, plain: str) -> str | None:
        if not ASK.search(plain):
            return None
        kinds = self.kinds(child)
        if not kinds:
            return "I don't keep anything about you."
        return f"I keep {spoken_list(kinds)}. Your grown-ups can see them too."
