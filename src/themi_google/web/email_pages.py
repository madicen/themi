"""Emails to archive (F16b): each person's own offers to archive noise, to archive all,
archive the ticked ones or keep the ticked ones. No route takes a member id.

WS19: grouped by sender, a whole sender ticked at once, "Always archive from ..." on the
sender (a standing rule, through the trust tiers), and a bar that says what it will do, with
Undo after an archive."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.web.kit import Kit, Undo
from themi_google import keys
from themi_google.noise_digest import NoiseDigest

PAGE = "/email/noise"


def archive_words(count: int) -> str:
    return f"Archive all {count}" if count != 1 else "Archive it"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def noise() -> NoiseDigest | None:
        return app.services.maybe(keys.noise)

    @router.get(PAGE, response_class=HTMLResponse)
    def noise_page(request: Request) -> HTMLResponse:
        session = kit.current(request)
        digest = noise()
        senders = digest.by_sender(session.member) if digest else []
        total = sum(len(g.emails) for g in senders)
        return kit.with_flash(
            request,
            "email_noise.html",
            session,
            senders=senders,
            total=total,
            archive_all=archive_words(total),
            rules=digest.rules(session.member) if digest else [],
        )

    @router.post(PAGE)
    async def answer_noise(request: Request) -> Response:
        session, form = await kit.checked(request)
        digest = noise()
        if digest is None:
            return kit.not_set_up(PAGE, "Email isn't set up.", "gmail")
        member = session.member
        posted = await request.form()
        ticked = [str(i) for i in posted.getlist("action")]
        ids = [int(i) for i in ticked if i.isdigit()]
        for sender in posted.getlist("sender"):  # a whole sender ticked: "account:address"
            account, _, address = str(sender).partition(":")
            if account.isdigit():
                ids += digest.of_sender(member, int(account), address)
        ids = list(dict.fromkeys(ids))
        do = form.get("do")
        if do == "all" or (do == "archive" and not ids):  # nothing ticked: the bar says all
            ids = [a.id for a in digest.waiting(member)]
        if not ids:
            return kit.redirect(PAGE, "Tick the ones you mean first.")
        if do == "keep":
            kept = await digest.keep(member, ids)
            return kit.redirect(PAGE, f"Kept {kept} in the inbox.")
        done, failed = await digest.archive(member, ids)
        message = f"Archived {done}." + (
            f" {failed} didn't go through; they're on the dashboard to try again." if failed else ""
        )
        archived = [i for i in ids if app.services.autonomy.action(i).status == "done"]
        undo = Undo(f"{PAGE}/undo", {"ids": ",".join(map(str, archived))}) if archived else None
        return kit.redirect(PAGE, message, undo)

    @router.post(f"{PAGE}/undo")
    async def undo_archive(request: Request) -> Response:
        """Undo: the ones just archived, back in the inbox."""
        session, form = await kit.checked(request)
        digest = noise()
        if digest is None:
            return kit.not_set_up(PAGE, "Email isn't set up.", "gmail")
        ids = [int(i) for i in str(form.get("ids", "")).split(",") if i.strip().isdigit()]
        back = await digest.unarchive(session.member, ids)
        return kit.redirect(PAGE, f"Back in the inbox: {back}." if back else "Nothing to undo.")

    @router.post(f"{PAGE}/always")
    async def always_archive(request: Request) -> Response:
        """Always archive from this sender: a standing rule, asked through the tiers."""
        session, form = await kit.checked(request)
        digest = noise()
        if digest is None:
            return kit.not_set_up(PAGE, "Email isn't set up.", "gmail")
        account = str(form.get("account", ""))
        if not account.isdigit():
            return kit.redirect(PAGE, "That isn't one of your inboxes.")
        said = await digest.always_archive(
            session.member, int(account), str(form.get("address", ""))
        )
        return kit.redirect(PAGE, said)

    @router.post(PAGE + "/rules/{rule_id:int}/stop")
    async def stop_rule(request: Request, rule_id: int) -> Response:
        session, _ = await kit.checked(request)
        digest = noise()
        if digest is None:
            return kit.not_set_up(PAGE, "Email isn't set up.", "gmail")
        rule = digest.stop_rule(session.member, rule_id)
        if rule is None:
            return kit.redirect(PAGE, "That isn't one of yours.")
        return kit.redirect(PAGE, f"Mail from {rule.name or rule.address} is asked about again.")

    return router
