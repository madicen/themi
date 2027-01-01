"""SY1: the stories that come with Themi, and how any story is told: its sentences, and the one or
two of them on the screen at a time. No database and no clock here.

Each was written for Themi, for a quiet morning: small animals and weather, nothing frightening
left open, no lesson, no holiday and nobody's name. Every word in them is one the reading voice
knows (SY3).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PAGE_LETTERS = 110  # two short sentences are on the screen together up to this
_ENDS = re.compile(r"(?<=[.!?\u2026])[\"\u201d\u2019']*\s+|\n+")


@dataclass(frozen=True)
class BuiltIn:
    key: str  # its address, its drawing's name and its recordings'
    title: str
    words: str


BUILT_IN = (
    BuiltIn(
        "snail", "Snail and the Puddle",
        "Snail woke up to the sound of rain. Drip, drop, it went on her shell. "
        "She put out one eye, and then the other. The whole garden was shining. "
        "In the middle of the path there was a puddle, as round as the moon. "
        "Snail went to see it. She went slowly, because that is how snails go. "
        "She passed a leaf. She passed a stone. She passed an ant carrying a crumb. "
        "When she got to the puddle, the rain had stopped. Snail looked in. "
        "Another snail looked back at her. Hello, said Snail. "
        "She waved one eye, and the other snail waved too. "
        "Then the sun came out, and the puddle turned to gold. "
        "They sat together for a long time, Snail and the snail in the water. "
        "Nobody was in a hurry. The path was warm, and the day was just beginning.",
    ),
    BuiltIn(
        "fox", "Fox in the Snow",
        "In the night, while everyone was sleeping, it snowed. "
        "Fox put his nose out of his den. The world had gone white and very quiet. "
        "He put down one paw. Crunch. He put down another. Crunch. "
        "He looked behind him, and there were his own feet, drawn in the snow. "
        "Fox walked around a tree and made a circle. He walked to the gate and made a line. "
        "A bird had been there before him, and had drawn tiny stars. "
        "A rabbit had been there too, and had drawn long feet and short feet. "
        "Fox read them all, like a letter. Good morning, said the bird. "
        "Good morning, said the rabbit. Fox walked home the long way, writing good morning back. "
        "Then he curled up with his tail over his nose, and watched the snow come down again.",
    ),
    BuiltIn(
        "bear", "Bear Listens",
        "Bear woke up first. The cave was dark, and everyone else was still asleep. "
        "Bear lay very still and listened. "
        "He heard his mother breathing, slow and deep, like the sea. "
        "He heard his brother turn over. He heard a drop of water fall from the roof. Plop. "
        "Far away, one bird sang one note. Then it stopped, to think. "
        "Bear listened to the quiet in between. It was a soft kind of quiet, like a blanket. "
        "The bird sang again, two notes this time. Another bird answered. "
        "A little gray light came in at the door, and then a little gold. "
        "Bear heard the wind wake up in the trees. He heard the river, which never sleeps at all. "
        "He counted the sounds on his paws, and when he ran out of paws, he began again. "
        "The morning was coming, all by itself, and Bear was there to hear it.",
    ),
    BuiltIn(
        "cloud", "The Slow Cloud",
        "There was once a small cloud who liked to go slowly. "
        "The big clouds hurried by on their way to the sea. Come on, they called. "
        "I am looking at something, said the small cloud. "
        "She looked at a hill with sheep on it. She looked at a boy's red kite. "
        "She looked at a pond, and saw herself, and changed into the shape of a fish. "
        "Then she changed into the shape of a shoe. "
        "A cow in the field was hot, so the small cloud stopped above her and made some shade. "
        "Thank you, said the cow. In the evening, the sky turned pink, and the small cloud turned "
        "pink too. The big clouds had gone by so fast that they missed it. "
        "The small cloud stayed until the first star came out. Hello, she said. "
        "Then she went on her way, slowly, over the sleeping hills.",
    ),
    BuiltIn(
        "mouse", "Mouse Makes Breakfast",
        "Mouse was making breakfast. She had one oat, one raspberry, and a spoon. "
        "She put the oat in the pot. She stirred it, around and around. "
        "The kitchen began to smell warm. Tap, tap, tap. It was Beetle at the door. "
        "I smelled something nice, said Beetle. Come in, said Mouse. "
        "Beetle had brought a drop of honey on a leaf. In it went. "
        "Tap, tap, tap. It was Moth, who was just on her way to bed. "
        "Moth had brought a pinch of cinnamon. In it went. "
        "Mouse stirred the pot around and around. "
        "Then she cut the raspberry into three. It is quite hard to cut a raspberry into three, "
        "so the pieces were not the same, and nobody minded. "
        "They ate at the window and watched the sun come up over the wall. "
        "There was even a little left for later.",
    ),
    BuiltIn(
        "duck", "Duck Finds a Feather",
        "Duck found a feather on the pond. It was white, and it curled at the end like a smile. "
        "Is this yours? she asked Frog. Frog looked at his smooth green arms. "
        "No, he said, but it would make a good boat. So they put a ladybug on it, "
        "and she sailed to the other side and back. "
        "Is this yours? Duck asked Squirrel. No, said Squirrel, but it would make a good brush. "
        "So she brushed the dust from her step. "
        "Is this yours? Duck asked Swan. Swan looked at the feather, and looked at her wing. "
        "It was, she said. But I have plenty. You keep it. "
        "Duck took the feather home and put it in her nest, just under her chin. "
        "It was a boat, and a brush, and a present. "
        "And all that night, it was the softest pillow on the pond.",
    ),
)  # fmt: skip
BY_KEY = {s.key: s for s in BUILT_IN}


def sentences(words: str) -> list[str]:
    """Each sentence, as it's read and marked; a line break ends one too."""
    return [s for part in _ENDS.split(words) if (s := " ".join(part.split()))]


def pages(said: list[str]) -> list[list[int]]:
    """Which sentences are on the screen together: one, or two short ones."""
    out: list[list[int]] = []
    for n, sentence in enumerate(said):
        last = out[-1] if out else None
        if last and len(last) < 2 and len(said[last[0]]) + len(sentence) < PAGE_LETTERS:
            last.append(n)
        else:
            out.append([n])
    return out
