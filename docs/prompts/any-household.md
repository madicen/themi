# Any household: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| HH1 | Any household: quick fixes: our names and Telegram in what everyone sees | Any household | [x] |

### HH1 · Any household: quick fixes: our names and Telegram in what everyone sees
Status: [x] (2026-12-28)
Depends on: none
Read first: [the audit](research/family-assumptions.md), T1, D2, D4, P1 and P2.
- The persona names the surfaces this Themi has, not "over Telegram" (family and empty templates).
- The recipe picture's label is the household's name ("THE MADICENS' RECIPE" for us), shortened when it's long.
- "That link doesn't open her story any more" goes through `spoken()`. The "Who to call" hint, the weather
  sample and the Tween guide use made-up names.
- The converter: "Help her get dressed" and "Bring her inside" come out right for he and they (failing tests first).
Energy: none.
Tests: the persona with only the web chat, only Slack, and both; the label for a long and an empty name;
the new `test_spoken.py` cases.

Notes: the persona has a `{surfaces}` place, filled from `ChannelSet.in_words()`. With Telegram only
it reads as before. `card_svg` takes the household's name; with none it's "FAMILY RECIPE", which is what the
picture goldens now have. The converter knows "help/let her <verb>" and "bring/drive her home"; "bring her bag"
stays a possessive. A line with a verb it doesn't list still reads as a possessive.
