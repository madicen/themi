"""The app's secret runs out, two years after it's made at the latest, and then nobody's Outlook is
read. The admins hear a month before, and once more if it comes to that (IN11a)."""

from __future__ import annotations

from datetime import date, timedelta

from themi import clock
from themi.accounts import AccountStore
from themi.channels.outbox import Outbox, Priority
from themi.localtime import to_local
from themi.storage.meta import remember, remembered
from themi_microsoft.sign_in import MicrosoftAccounts

AHEAD = timedelta(days=30)
TOLD = "microsoft.secret_told"  # which of the two, for which secret
SOON = (
    "The secret that lets Themi read Outlook runs out on {day}. A new one takes a few minutes: "
    "the steps are under Microsoft accounts on the Modules page. Nobody has to sign in again."
)
REFUSED = (
    "Microsoft isn't accepting Themi's own app any more, so Outlook isn't being read. That's "
    "usually its secret running out. The steps for a new one are under Microsoft accounts on the "
    "Modules page, and nobody has to sign in again."
)


class SecretEnd:
    def __init__(
        self, store: AccountStore, outbox: Outbox, accounts: MicrosoftAccounts, ends: date
    ) -> None:
        self.store = store
        self.outbox = outbox
        self.accounts = accounts
        self.ends = ends

    async def check(self) -> None:
        family = self.store.get_family()
        today = to_local(clock.now(), family.timezone if family else "UTC").date()
        if self.accounts.app_refused:
            await self._tell("refused", REFUSED)
        elif self.ends - AHEAD <= today <= self.ends:
            await self._tell("soon", SOON.format(day=f"{self.ends:%-d %B}"))

    async def _tell(self, which: str, words: str) -> None:
        said = f"{which}:{self.ends}"
        before = remembered(self.store.db, TOLD)
        if before in (said, f"refused:{self.ends}"):
            return
        remember(self.store.db, TOLD, said)
        for member in self.store.list_members():
            if member.is_admin:
                await self.outbox.send(member, words, priority=Priority.NORMAL, kind="system")
