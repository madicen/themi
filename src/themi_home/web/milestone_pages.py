"""KG3: her checklist before a visit, for her guardians: the CDC's items for her age at the
visit, each with its mark, the visit's questions beside them, and "Export for the visit"."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import Child
from themi.core import keys
from themi.web.kit import Kit
from themi_home.milestones_visit import BeforeVisit


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def found(request: Request, child_id: int) -> tuple[BeforeVisit, Child] | None:
        before = kit.app.services.maybe(keys.before_visit)
        session = kit.current(request)
        if before is None or not before.milestones.children.can_act_for(
            session.member.id, child_id
        ):
            return None
        child = before.store.get_child(child_id)
        return (before, child) if before.milestones.children_kept(child) else None

    def missing() -> Response:
        return Response("Not found", status_code=404)

    @router.get("/children/{child_id:int}/milestones", response_class=HTMLResponse)
    def checklist(request: Request, child_id: int) -> Response:
        hit = found(request, child_id)
        if hit is None:
            return missing()
        before, child = hit
        session = kit.current(request)
        return kit.with_flash(
            request,
            "milestones_visit.html",
            session,
            page=before.page(session.member, child),
            child=child,
        )

    @router.post("/children/{child_id:int}/milestones")
    async def mark(request: Request, child_id: int) -> Response:
        hit = found(request, child_id)
        if hit is None:
            return missing()
        before, child = hit
        session, form = await kit.checked(request)
        url = f"/children/{child_id}/milestones"
        item = str(form.get("item", ""))
        try:
            if form.get("action") == "ask":
                before.add_question(session.member, child, item)
                return kit.redirect(url, "Added to the visit's questions.")
            before.mark(session.member, child, item, str(form.get("mark", "")))
        except (ValueError, PermissionError) as exc:
            return kit.redirect(url, str(exc))
        return kit.redirect(url)

    @router.get("/children/{child_id:int}/milestones.pdf")
    def export(request: Request, child_id: int) -> Response:
        hit = found(request, child_id)
        if hit is None:
            return missing()
        before, child = hit
        page = before.page(kit.current(request).member, child)
        if page is None:
            return missing()
        name = f"{child.called}-{page.age.replace(' ', '-')}-checklist.pdf"
        return Response(
            before.pdf(page),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
            },
        )

    return router
