"""KS1: choosing her jobs, with a parent: the family's chores with who does them now and the
help library's age note, up to three picked until the season's end, a swap or a drop at any
time. Open it on the wall with her, or on a phone beside her."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import InvalidValue, PermissionDenied
from themi.core import keys
from themi.web.kit import Kit
from themi_home.school import MAX_JOBS, SchoolJobs

PAGE = "/children/jobs"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def jobs() -> SchoolJobs | None:
        return kit.app.services.maybe(keys.school_jobs)

    @router.get(PAGE, response_class=HTMLResponse)
    def page(request: Request, child: int = 0) -> Response:
        found = jobs()
        if found is None:
            return Response("Not found", status_code=404)
        session = kit.current(request)
        children = kit.app.services.get(keys.children)
        hers = [c for c in found.school_age() if children.can_act_for(session.member.id, c.id)]
        chosen = next((c for c in hers if c.id == child), hers[0] if hers else None)
        return kit.with_flash(
            request, "school_jobs.html", session, kids=hers, child=chosen,
            choices=found.choices(chosen) if chosen else [],
            jobs=found.jobs(chosen.id) if chosen else [],
            until=(found.current_choosing(chosen.id) or found.until()) if chosen else None,
            chose=found.current_choosing(chosen.id) is not None if chosen else False,
            most=MAX_JOBS,
        )  # fmt: skip

    @router.post(PAGE)
    async def change(request: Request) -> Response:
        found = jobs()
        if found is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request)
        me, action = session.member, str(form.get("action", ""))
        child = int(str(form.get("child", "0")) or 0)
        back = f"{PAGE}?child={child}"
        try:
            if action == "choose":
                picked = [int(str(v)) for v in (await request.form()).getlist("task")]
                until = str(form.get("until", "")).strip()
                chosen = found.choose(
                    me, child, picked, date.fromisoformat(until) if until else None
                )
                if not chosen:
                    return kit.redirect(back, "None this season. That's a fine answer.")
                return kit.redirect(back, "Her jobs: " + ", ".join(j.title for j in chosen) + ".")
            if action == "swap":
                job = found.swap(me, int(form.get("job", 0)), int(form.get("task", 0)))
                return kit.redirect(back, f"Swapped: {job.title} is hers now.")
            if action == "drop":
                found.drop(me, int(form.get("job", 0)))
                return kit.redirect(back, "Given back.")
            if action == "allow":
                found.allow(me, child, int(form.get("task", 0)))
                return kit.redirect(back, "She can pick that one.")
        except (InvalidValue, PermissionDenied, ValueError) as exc:
            return kit.redirect(back, str(exc))
        return kit.redirect(back)

    return router
