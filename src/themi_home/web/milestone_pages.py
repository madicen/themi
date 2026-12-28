"""KG3: her checklist before a visit, for her guardians: the CDC's items for her age at the
visit, each with its mark, the visit's questions beside them, and "Export for the visit".

KG4: her story for her guardians (photos, grandparent links, the PDF), and by a link's
token for a grandparent: the story and nothing else, no sign-in, until it's revoked."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import Child
from themi.web.kit import Kit
from themi_home import keys
from themi_home.milestones_story import Story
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

    def checklist_for(request: Request, child_id: int) -> tuple[BeforeVisit, Child] | None:
        """KG5: no checklist past the Little stage."""
        hit = found(request, child_id)
        return hit if hit is not None and hit[0].milestones.has_checklists(hit[1]) else None

    def missing() -> Response:
        return Response("Not found", status_code=404)

    @router.get("/children/{child_id:int}/milestones", response_class=HTMLResponse)
    def checklist(request: Request, child_id: int) -> Response:
        hit = checklist_for(request, child_id)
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
        hit = checklist_for(request, child_id)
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
        hit = checklist_for(request, child_id)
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

    # ----- KG4: her story ---------------------------------------------------------

    def story_for(request: Request, child_id: int) -> tuple[Story, Child] | None:
        hit = found(request, child_id)
        story = kit.app.services.maybe(keys.story)
        return (story, hit[1]) if hit is not None and story is not None else None

    def private(response: Response) -> Response:
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Robots-Tag"] = "noindex"
        return response

    def picture(story: Story, entry_id: int) -> Response:
        photo = story.photo(entry_id)
        if photo is None:
            return missing()
        return private(Response(photo[1], media_type=photo[0]))

    @router.get("/children/{child_id:int}/story", response_class=HTMLResponse)
    def story_page(request: Request, child_id: int) -> Response:
        hit = story_for(request, child_id)
        if hit is None:
            return missing()
        story, child = hit
        session = kit.current(request)
        return kit.with_flash(
            request,
            "milestones_story.html",
            session,
            child=child,
            months=story.months(session.member, child),
            links=story.links(session.member, child),
            token="",
        )

    @router.post("/children/{child_id:int}/story/photo")
    async def add_photo(request: Request, child_id: int) -> Response:
        hit = story_for(request, child_id)
        if hit is None:
            return missing()
        story, child = hit
        session, form = await kit.checked(request)
        url = f"/children/{child_id}/story"
        upload = form.get("photo")
        if upload is None or isinstance(upload, str):
            return kit.redirect(url, "Choose a photo first.")
        try:
            entry_id = int(str(form.get("entry", "")))
            if story.milestones.get(entry_id).child_id != child.id:
                raise LookupError
            story.add_photo(session.member, entry_id, await upload.read())
        except (ValueError, PermissionError) as exc:
            return kit.redirect(url, str(exc))
        except LookupError:
            return missing()
        return kit.redirect(url, "Photo added.")

    @router.get("/children/{child_id:int}/story/photo/{entry_id:int}")
    def own_photo(request: Request, child_id: int, entry_id: int) -> Response:
        hit = story_for(request, child_id)
        if hit is None or not hit[0].shown(hit[1], entry_id):
            return missing()
        return picture(hit[0], entry_id)

    @router.post("/children/{child_id:int}/story/links")
    async def links(request: Request, child_id: int) -> Response:
        hit = story_for(request, child_id)
        if hit is None:
            return missing()
        story, child = hit
        session, form = await kit.checked(request)
        url = f"/children/{child_id}/story"
        try:
            if form.get("action") == "revoke":
                story.revoke(session.member, child, int(str(form.get("link", "0"))))
                return kit.redirect(url, child.spoken("That link doesn't open her story any more."))
            who = str(form.get("for_whom", ""))
            token = story.make_link(session.member, child, who)
        except (ValueError, PermissionError) as exc:
            return kit.redirect(url, str(exc))
        return kit.redirect(
            url, f"Send this link to {' '.join(who.split())}: {story.url(token)} (shown once)"
        )

    @router.get("/children/{child_id:int}/story.pdf")
    def story_pdf(request: Request, child_id: int) -> Response:
        hit = story_for(request, child_id)
        if hit is None:
            return missing()
        story, child = hit
        return private(
            Response(
                story.pdf(child),
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{child.called}-story.pdf"'},
            )
        )

    # ----- KG4: a grandparent's link -------------------------------------------------

    def shared(token: str) -> tuple[Story, Child] | None:
        story = kit.app.services.maybe(keys.story)
        link = story.live(token) if story is not None else None
        if story is None or link is None:
            return None
        return story, story.store.get_child(link["child_id"])

    @router.get("/story/{token}", response_class=HTMLResponse)
    def shared_story(request: Request, token: str) -> Response:
        hit = shared(token)
        if hit is None:
            return private(
                kit.page(request, "milestones_story.html", status=410, child=None, token="")
            )
        story, child = hit
        return private(
            kit.page(
                request,
                "milestones_story.html",
                child=child,
                months=story.months(None, child),
                links=[],
                token=token,
            )
        )

    @router.get("/story/{token}/photo/{entry_id:int}")
    def shared_photo(token: str, entry_id: int) -> Response:
        hit = shared(token)
        if hit is None or not hit[0].shown(hit[1], entry_id):
            return missing()
        return picture(hit[0], entry_id)

    return router
