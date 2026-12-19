"""The Google pack's keys, with the core's (`themi.core.keys`, AR5a)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from themi.core.keys import *  # noqa: F403
from themi.modules.registry import Key

if TYPE_CHECKING:
    from themi_cozyla.cozyla_todos import CozylaTodos
    from themi_google.calendar_copies import CalendarCopies
    from themi_google.calendar_moves import CalendarMoves
    from themi_google.connectors.gcal import CalendarSync
    from themi_google.connectors.gmail import GmailSync
    from themi_google.expected import ExpectedEmails
    from themi_google.google_tasks import GoogleTasksInbox
    from themi_google.noise_digest import NoiseDigest
    from themi_google.senders import SenderSuggestions
    from themi_google.task_blocks import TaskBlocks
    from themi_google.triage import EmailTriage
    from themi_home.recipes import Recipes

gmail: Key[GmailSync] = Key("GmailSync")
calendar: Key[CalendarSync] = Key("CalendarSync")
calendar_copies: Key[CalendarCopies] = Key("CalendarCopies")
calendar_moves: Key[CalendarMoves] = Key("CalendarMoves")  # MV1
task_blocks: Key[TaskBlocks] = Key("TaskBlocks")
senders: Key[SenderSuggestions] = Key("SenderSuggestions")
triage: Key[EmailTriage] = Key("EmailTriage")
noise: Key[NoiseDigest] = Key("NoiseDigest")
expected: Key[ExpectedEmails] = Key("ExpectedEmails")
google_tasks: Key[GoogleTasksInbox] = Key("GoogleTasksInbox")

# What this pack asks the home and Cozyla packs for, when they're there.
wall: Key[CozylaTodos] = Key("CozylaTodos")
recipes: Key[Recipes] = Key("Recipes")
