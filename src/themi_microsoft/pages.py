"""Going to Microsoft to sign in, and coming back (IN11a). The rest of Accounts is the core's."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from themi.accounts import AccountsError
from themi.web.kit import Kit
from themi_microsoft.sign_in import CALLBACK_PATH, MicrosoftAccounts, SignInError

START = "/accounts/microsoft/sign-in"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def accounts() -> MicrosoftAccounts:
        return kit.app.services.get(MicrosoftAccounts)

    @router.post(START)
    async def start(request: Request) -> Response:
        session, _ = await kit.checked(request)
        there = accounts()
        url = there.start_url(session.member, there.redirect_uri(kit.ctx.base_url))
        return RedirectResponse(url, status_code=303)

    @router.get(CALLBACK_PATH, response_class=HTMLResponse)
    async def back(request: Request, state: str = "", code: str = "", error: str = "") -> Response:
        session, there = kit.current(request), accounts()
        if error:
            return kit.redirect(
                "/accounts", "Signing in at Microsoft was cancelled, so nothing changed."
            )
        if not state or not code:
            return kit.redirect("/accounts")
        try:
            account, new = await there.finish(
                session.member, state, code, there.redirect_uri(kit.ctx.base_url)
            )
        except (SignInError, AccountsError) as exc:
            return kit.redirect("/accounts", str(exc))
        if new:
            return kit.redirect(f"/accounts/{account.id}/uses?new=1")
        return kit.redirect("/accounts", f"{account.address} is working again.")

    return router
