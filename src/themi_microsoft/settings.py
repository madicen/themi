"""The household's own Microsoft app, for every Microsoft module (IN11a)."""

from __future__ import annotations

from datetime import date
from typing import Self

from pydantic import model_validator

from themi.core.connector_settings import require_https, require_together
from themi.modules.settings import ModuleSettings, env_field
from themi.storage.secrets import Secret
from themi_microsoft.sign_in import MicrosoftConfig


class MicrosoftSettings(ModuleSettings):
    client_id: str = env_field(
        "MICROSOFT_CLIENT_ID", "", ask="Application (client) ID",
        help="entra.microsoft.com, App registrations, your app's Overview",
    )  # fmt: skip
    client_secret: Secret | None = env_field(
        "MICROSOFT_CLIENT_SECRET", secret=True, ask="Client secret (its Value, not its ID)",
        help="Certificates & secrets; Microsoft shows it once",
    )  # fmt: skip
    secret_ends: str = env_field(
        "MICROSOFT_SECRET_ENDS", "", ask="The day the secret expires",
        help="Beside the secret at Microsoft. Themi reminds an admin a month before.",
        placeholder="2028-10-31",
    )  # fmt: skip
    # Endpoint overrides, only for pointing Themi at a local fake.
    login_url: str = env_field("MICROSOFT_LOGIN_URL", "")
    graph_url: str = env_field("MICROSOFT_GRAPH_URL", "")

    @model_validator(mode="after")
    def _together(self) -> Self:
        require_together(
            "MICROSOFT_CLIENT_ID", "MICROSOFT_CLIENT_SECRET", self.client_id, self.client_secret
        )
        for name, url in (
            ("MICROSOFT_LOGIN_URL", self.login_url), ("MICROSOFT_GRAPH_URL", self.graph_url),
        ):  # fmt: skip
            require_https(name, url)
        if self.client_id and not self.secret_ends:
            raise ValueError("MICROSOFT_SECRET_ENDS is needed: the day the secret expires")
        if self.secret_ends:
            try:
                date.fromisoformat(self.secret_ends)
            except ValueError:
                raise ValueError(
                    "MICROSOFT_SECRET_ENDS is a date like 2028-10-31, year first"
                ) from None
        return self

    @property
    def ends(self) -> date:
        return date.fromisoformat(self.secret_ends)

    def config(self) -> MicrosoftConfig | None:
        if not self.client_id or self.client_secret is None:
            return None
        elsewhere = {
            name: url.rstrip("/")
            for name, url in (("login_url", self.login_url), ("graph_url", self.graph_url))
            if url
        }
        return MicrosoftConfig(self.client_id, self.client_secret, **elsewhere)
