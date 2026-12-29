"""Signing in at Microsoft, and the accounts signed in (IN11a; the Themi Mail Plan, "Outlook").

Each household registers an app of its own at Microsoft, so there is no company between them and
their mail. A person signs in on Microsoft's own page and comes back with a code; what Themi keeps
is the refresh token, encrypted, and an access token in memory until a minute before it ends.

- Microsoft may give a new refresh token whenever the old one is used. The newest is the one kept.
- Microsoft has no way for an app to give one account's access back: removing an account here
  forgets it, and its owner can take Themi off the list at Microsoft.
- The app's own secret lasts two years at most. When Microsoft refuses it, nothing is wrong with
  anyone's account: they count as not answering, and an admin hears (`secret_end`).
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from themi import clock
from themi.accounts import AccountStore, LinkedAccount, Member
from themi.accounts.sign_ins import SignInGone, SignIns
from themi.http import tls
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

PROVIDER = "microsoft"  # `LinkedAccount.provider`
CALLBACK_PATH = "/auth/microsoft/callback"
TIMEOUT = 20.0
EARLY_REFRESH = timedelta(minutes=1)
# What an account can be used for, by what Microsoft calls the permission it can't do without
USES = {
    "mail": "Mail.ReadWrite",
    "calendar": "Calendars.ReadWrite",
    "contacts": "Contacts.Read",
    "tasks": "Tasks.ReadWrite",  # IN18: To Do
    "groceries": "Tasks.ReadWrite",  # IN19: a list there
}
ALWAYS = ("offline_access", "User.Read")  # a refresh token, and whose account it is
GRAPH_NAME = "https://graph.microsoft.com/"  # how Microsoft may write a permission's name in full


@dataclass(frozen=True)
class MicrosoftConfig:
    client_id: str
    client_secret: Secret = field(repr=False)
    login_url: str = "https://login.microsoftonline.com/common/oauth2/v2.0"
    graph_url: str = "https://graph.microsoft.com/v1.0"


class SignInError(Exception):
    """Something to tell the person, in plain words."""


class AccessTakenBack(SignInError):
    """Microsoft no longer takes this account's sign-in."""


class AppRefused(SignInError):
    """Microsoft refused Themi's own app: its secret has run out, or is wrong."""


@dataclass(frozen=True)
class AccessToken:
    token: Secret = field(repr=False)
    expires_at: datetime


def _names(scopes: str) -> set[str]:
    return {s.removeprefix(GRAPH_NAME).lower() for s in scopes.split()}


class MicrosoftAccounts:
    def __init__(self, store: AccountStore, config: MicrosoftConfig) -> None:
        self.store = store
        self.config = config
        self.sign_ins = SignIns(store.db, store.cipher)
        self.wanted: set[str] = set()  # the uses that this Themi's modules have
        self.app_refused = False
        self._tokens: dict[int, AccessToken] = {}
        self._turns: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    # ----- signing in -------------------------------------------------------------------

    @staticmethod
    def redirect_uri(site_url: str) -> str:
        return f"{site_url.rstrip('/')}{CALLBACK_PATH}"

    def start_url(self, member: Member, redirect_uri: str) -> str:
        """Microsoft's page, asking for what the loaded modules use and no more."""
        begun = self.sign_ins.begin("link", redirect_uri, member.id)
        params = {
            "client_id": self.config.client_id,
            "response_type": "code",
            "response_mode": "query",
            "redirect_uri": redirect_uri,
            "scope": " ".join(dict.fromkeys([*ALWAYS, *(USES[u] for u in sorted(self.wanted))])),
            "state": begun.state,
            "code_challenge": begun.challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",  # else a second account is quietly the first again
        }
        return f"{self.config.login_url}/authorize?{urlencode(params)}"

    async def finish(
        self, member: Member, state: str, code: str, redirect_uri: str
    ) -> tuple[LinkedAccount, bool]:
        """The account, and whether there's something new its owner hasn't said yes to: what
        it's used for starts switched off. `member` is who's signed in here, and has to be who
        began it, or someone could be led to add their account to another person's."""
        try:
            claimed = self.sign_ins.claim(state, redirect_uri)
        except SignInGone as exc:
            raise SignInError(str(exc)) from exc
        if claimed.member_id != member.id:
            raise SignInError("That sign-in was started by someone else here.")
        try:
            body = await self._ask_token(
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "code_verifier": claimed.verifier.reveal(),
                }
            )
        except AccessTakenBack as exc:  # a bad code or verifier
            raise SignInError(
                "Microsoft turned that sign-in down. Starting again usually works."
            ) from exc
        access, refresh = self._access(body), str(body.get("refresh_token") or "")
        granted = _names(str(body.get("scope", "")))
        uses = {u for u in self.wanted if USES[u].lower() in granted}
        if not uses or not refresh:
            raise SignInError(
                "Microsoft wasn't allowed to share anything, so nothing was added. Signing in "
                "again and accepting works."
            )
        address = await self._address(access.token)
        there = self.store.linked_account_by_address(PROVIDER, address)
        if there is not None and there.member_id != member.id:
            raise SignInError(f"{address} is already linked by someone else here.")
        with self.store.db.transaction():
            if there is not None:
                self.store.replace_refresh_token(there.id, Secret(refresh))
                self.store.set_linked_account_enabled(there.id, True)
                self.store.set_account_uses(there.id, uses)
                account = self.store.get_linked_account(there.id)
            else:
                account = self.store.add_linked_account(
                    member, member.id, PROVIDER, address, Secret(refresh), uses=uses
                )
            new = uses - set(there.uses if there is not None else ())
            for use in new:
                account = self.store.switch_account_use(member, account.id, use, False)
        self._tokens[account.id] = access
        log.info("Signed in to a Microsoft account (%s) for member %s", account.id, member.id)
        return account, bool(new)

    # ----- access tokens ----------------------------------------------------------------

    def forget(self, account_id: int) -> None:
        """Drop the access token: Microsoft just refused it, or the account was removed."""
        self._tokens.pop(account_id, None)

    async def access_token(self, account_id: int) -> Secret:
        async with self._turns[account_id]:  # two at once would each use up a refresh token
            if self.store.get_linked_account(account_id).retired:
                self.forget(account_id)
                raise SignInError("That account was retired, so Themi doesn't use it any more.")
            held = self._tokens.get(account_id)
            if held is not None and held.expires_at - EARLY_REFRESH > clock.now():
                return held.token
            body = await self._ask_token(
                {
                    "grant_type": "refresh_token",
                    "refresh_token": self.store.refresh_token(account_id).reveal(),
                }
            )
            fresh = self._access(body)
            if body.get("refresh_token"):
                self.store.replace_refresh_token(account_id, Secret(str(body["refresh_token"])))
            self._tokens[account_id] = fresh
            return fresh.token

    # ----- HTTP -------------------------------------------------------------------------

    @staticmethod
    def _access(body: dict[str, Any]) -> AccessToken:
        if not body.get("access_token"):
            raise SignInError("Microsoft didn't send an access token.")
        lasts = timedelta(seconds=int(body.get("expires_in", 3600)))
        return AccessToken(Secret(str(body["access_token"])), clock.now() + lasts)

    async def _address(self, token: Secret) -> str:
        body = await self._send(
            "GET", f"{self.config.graph_url}/me", params={"$select": "mail,userPrincipalName"},
            headers={"Authorization": f"Bearer {token.reveal()}"},
        )  # fmt: skip
        address = str(body.get("mail") or body.get("userPrincipalName") or "").strip().lower()
        if "@" not in address:
            raise SignInError("Microsoft didn't say which account this is.")
        return address

    async def _ask_token(self, form: dict[str, str]) -> dict[str, Any]:
        app = {
            "client_id": self.config.client_id,
            "client_secret": self.config.client_secret.reveal(),
        }
        body = await self._send("POST", f"{self.config.login_url}/token", data={**form, **app})
        self.app_refused = False
        return body

    async def _send(self, method: str, url: str, **more: Any) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(verify=tls(), timeout=TIMEOUT) as client:
                response = await client.request(method, url, **more)
        except httpx.HTTPError as exc:
            log.warning("A Microsoft sign-in request failed (%s)", type(exc).__name__)
            raise SignInError(
                "Microsoft couldn't be reached. Trying again soon usually works."
            ) from exc
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.status_code == 200:
            return body
        error = body.get("error", "")
        log.info("Microsoft refused a sign-in: HTTP %s %s", response.status_code, error)
        if error in ("invalid_grant", "interaction_required", "consent_required"):
            raise AccessTakenBack("Microsoft no longer takes this sign-in.")
        if error in ("invalid_client", "unauthorized_client"):
            self.app_refused = True
            raise AppRefused(
                "Microsoft refused Themi's own app, so an admin needs to look at its secret on "
                "the Modules page."
            )
        raise SignInError("Microsoft turned that down. Trying again from the start usually works.")
