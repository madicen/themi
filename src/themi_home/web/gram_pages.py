"""F76d (idea #320): the Guides page's "Weigh it after all", for a name Themi decided
wasn't worth weighing. The gram weights module's page: the Guides page is the guides'."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from themi.web.kit import Kit
from themi_home.gram_weights import WEIGH_AFTER_ALL, GramWeights


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    @router.post(WEIGH_AFTER_ALL)
    async def weigh_after_all(request: Request) -> Response:
        _, form = await kit.checked(request)
        weights = app.services.maybe(GramWeights)
        name = weights.weigh_after_all(str(form.get("key", ""))) if weights else None
        if name is None:
            return kit.redirect("/guides", "That one is weighed already.")
        return kit.redirect("/guides", f"A weighing task for {name} comes at the next check.")

    return router
