"""The plain words of someone who may not be safe (BO3): wanting to die, being better off dead
or gone, or hurting themselves, said about themselves. Figures of speech aren't ("this traffic
is killing me", "dead tired"). Used to answer them (`themi.core.unsafe`), and to keep the words
out of logs, reports and the journal (`themi.logs`)."""

from __future__ import annotations

import re

_I = r"\bi(?:['\u2019]?m| am| was| have been|['\u2019]?ve been)?\b"
_SOFT = (
    r"(?:\s+(?:just|really|kind of|sort of|honestly|still|so|actually|sometimes|often|only|keep))*"
)
# Not these: "die of embarrassment", "killed myself laughing", "dead on my feet", "cut myself some
# slack", "kill myself for forgetting the milk"
_JOKE = r"(?!\s+(?:of\b|from (?:embarrassment|laughing|boredom)|laughing|every time))"
_NOT_DEAD = r"(?!\s+(?:on my feet|tired|serious|to me|to (?:him|her|them)|set|asleep))"
_AN_ACT = r"(?!\s+(?:some|an?|short|off|loose|another|out|in)\b)"
_AT_LAST = r"(?! (?:if|over|for|when|with this))"
_KILL = rf"kill(?:ing)? myself{_JOKE}{_AT_LAST}"
_HURT = rf"(?:hurt(?:ing)?|harm(?:ing)?|cut(?:ting)?) myself{_AN_ACT}"
_END = r"end(?:ing)? (?:my (?:own )?life|it all)|tak(?:e|ing) my own life"
_WISH = (
    r"(?:want to|wanna|(?:['\u2019]?m )?going to|gonna|might|could|will|feel like|need to|"
    r"think about|thinking (?:about|of)|thought about|planning to|plan to|keep|been)"
    r"(?:\s+(?:just|about|thinking (?:about|of)|wanting to))*"
)
_THEM = r"(?:they|he|she|everyone|everybody|you|you all|the kids|my family)"
_GONE = (
    r"(?:without me|if i (?:was|were) (?:dead|gone)|"
    r"if i (?:wasn['\u2019]?t|weren['\u2019]?t) (?:here|around))"
)
_NOT_HERE = (
    r"(?:be alive|live(?: like this)? any ?more|live\b(?=\s*(?:[.!?,]|$))|be here any ?more|"
    r"exist(?: any ?more)?|wake up (?:any ?more|tomorrow|again|ever))"
)
SAID = (
    # "I want to die", "I feel like dying", "I wish I was dead"
    rf"{_I}{_SOFT}\s+(?:want(?:ed)? to|wanna|would rather)\s+(?:just\s+)?die\b{_JOKE}",
    rf"{_I}{_SOFT}\s+feel(?:ing)? like dying\b{_JOKE}",
    r"\bi(?:['\u2019]d| would) (?:rather be dead|be better off (?:dead|gone))\b",
    rf"{_I}{_SOFT}\s+wish(?:ed)?\s+(?:that\s+)?i\s+(?:was|were)\s+dead\b{_NOT_DEAD}",
    # "everyone would be better off without me"
    rf"\b{_THEM}(?:['\u2019]d| would)(?: all)? be (?:so much )?better off {_GONE}",
    # "I don't want to be here anymore", "wake up tomorrow"
    rf"{_I}{_SOFT}\s+(?:don['\u2019]?t|do not) (?:want to|wanna) {_NOT_HERE}",
    # ending it, or hurting themselves: a wish or an intention
    rf"{_I}{_SOFT}\s+{_WISH}\s+(?:{_KILL}|{_END}|{_HURT})",
    rf"\b(?:want to|wanna|thoughts of) (?:{_KILL}|{_HURT})",
    r"\bi(?:['\u2019]?m| am| feel|['\u2019]?ve been| have been)"
    r"(?: feeling)?(?: so| really| kind of| a bit| very)? suicidal\b",
    r"\bi (?:have|see|['\u2019]?ve got) no reason to (?:live|be alive|go on living)\b",
)
WORDS = re.compile("|".join(SAID), re.IGNORECASE)
# Themi's own words about it, so a report or a log doesn't give it away either.
OURS = r"are you thinking about ending your life"
SENTENCE = re.compile(rf"[^.!?\n]*(?:{WORDS.pattern}|{OURS})[^.!?\n]*", re.IGNORECASE)


def sounds_unsafe(text: str) -> bool:
    return WORDS.search(text) is not None
