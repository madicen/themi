"""Google Calendar's client for each linked account."""

from __future__ import annotations

from themi.accounts import AccountStore
from themi_google.connectors.gcal.client import CalendarClient
from themi_google.connectors.google import GoogleAccounts


class CalendarSync:
    def __init__(self, store: AccountStore, google: GoogleAccounts) -> None:
        self.store = store
        self.google = google

    def client(self, account_id: int) -> CalendarClient:
        client = CalendarClient(
            self.google.oauth.config.calendar_url,
            lambda: self.google.access_token(account_id),
            lambda: self.google.forget_access_token(account_id),
        )
        client.tally = self.google.tally  # UC3
        return client
