"""CR10b1: the Google pack's settings (Google sign-in, the map service for travel).

They were fields of the core `Settings` before; the variable names, defaults and
messages are the same.
"""

from __future__ import annotations

from typing import Self

from pydantic import model_validator

from themi.core.connector_settings import require_https, require_together
from themi.modules.settings import ModuleSettings, env_field
from themi.storage.secrets import Secret
from themi_google.connectors.google.oauth import GoogleConfig


class GoogleSettings(ModuleSettings):
    """Google sign-in and linking (the google module; gmail, calendar, Google Tasks and the
    cookbook build on it)."""

    client_id: str = env_field(
        "GOOGLE_CLIENT_ID",
        "",
        ask="Google OAuth client id",
        help="console.cloud.google.com, APIs & Services, Credentials (a Web application)",
    )
    client_secret: Secret | None = env_field(
        "GOOGLE_CLIENT_SECRET", secret=True, ask="Google OAuth client secret"
    )
    # Endpoint overrides, only for pointing Themi at a local fake Google.
    auth_url: str = env_field("GOOGLE_AUTH_URL", "")
    token_url: str = env_field("GOOGLE_TOKEN_URL", "")
    revoke_url: str = env_field("GOOGLE_REVOKE_URL", "")
    userinfo_url: str = env_field("GOOGLE_USERINFO_URL", "")
    gmail_url: str = env_field("GOOGLE_GMAIL_URL", "")
    calendar_url: str = env_field("GOOGLE_CALENDAR_URL", "")
    tasks_url: str = env_field("GOOGLE_TASKS_URL", "")
    docs_url: str = env_field("GOOGLE_DOCS_URL", "")
    drive_url: str = env_field("GOOGLE_DRIVE_URL", "")
    sheets_url: str = env_field("GOOGLE_SHEETS_URL", "")  # EX4a
    people_url: str = env_field("GOOGLE_PEOPLE_URL", "")  # F66g: contacts
    # RC1a: not endpoints, but strings for the same config: Google's file picker.
    picker_api_key: str = env_field(
        "GOOGLE_PICKER_API_KEY", "", label="Picker API key, for choosing the cookbook"
    )
    project_number: str = env_field(
        "GOOGLE_PROJECT_NUMBER", "", label="Project number, for choosing the cookbook"
    )

    @model_validator(mode="after")
    def _pair(self) -> Self:
        require_together(
            "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", self.client_id, self.client_secret
        )
        return self

    def config(self) -> GoogleConfig | None:
        """Google sign-in and linking, if a client id and secret are set."""
        if not self.client_id or self.client_secret is None:
            return None
        overrides = {
            name: value
            for name in (
                "auth_url",
                "token_url",
                "revoke_url",
                "userinfo_url",
                "gmail_url",
                "calendar_url",
                "tasks_url",
                "docs_url",
                "drive_url",
                "sheets_url",
                "people_url",
                "picker_api_key",
                "project_number",
            )
            if (value := getattr(self, name))
        }
        return GoogleConfig(self.client_id, self.client_secret, **overrides)


class TravelSettings(ModuleSettings):
    # K4: TomTom's routing with live traffic; without it, a free geocoder and an estimate.
    tomtom_api_key: Secret | None = env_field(
        "TOMTOM_API_KEY",
        secret=True,
        ask="TomTom API key, for live traffic (blank: estimates)",
        help="developer.tomtom.com, free plan",
    )


class ParcelsSettings(ModuleSettings):
    """PT4: asking UPS and USPS about parcels, each with a free developer app's keys."""

    ups_client_id: str = env_field(
        "UPS_CLIENT_ID",
        "",
        ask="UPS client ID (blank: don't ask UPS)",
        help="developer.ups.com, an app with the Tracking product",
        required=False,
    )
    ups_client_secret: Secret | None = env_field(
        "UPS_CLIENT_SECRET", secret=True, ask="UPS client secret", required=False
    )
    usps_consumer_key: str = env_field(
        "USPS_CONSUMER_KEY",
        "",
        ask="USPS consumer key (blank: don't ask USPS)",
        help="developers.usps.com, an app with the Tracking API",
        required=False,
    )
    usps_consumer_secret: Secret | None = env_field(
        "USPS_CONSUMER_SECRET", secret=True, ask="USPS consumer secret", required=False
    )
    ask_carriers: bool = env_field(
        "PARCELS_ASK_CARRIERS",
        True,
        label="Ask the carriers about parcels with a tracking number",
        help="Off: parcels are followed from email alone.",
    )
    web_lookups: bool = env_field(  # PD2
        "PARCELS_WEB_LOOKUPS",
        True,
        label="Read other carriers' tracking pages",
        help=(
            "For carriers with no keys here (UniUni, Veho...): the link from the shipping "
            "email, read plainly or through Tavily. Off: those parcels follow email alone."
        ),
    )
    web_credits: int = env_field(  # PD3
        "PARCELS_WEB_CREDITS",
        200,
        label="Tavily credits a month for tracking pages",
        help=(
            "Of Tavily's free 1,000. Past three quarters, only parcels due today are "
            "rendered; at the share, none until the 1st (plain pages and email go on)."
        ),
    )
    ups_url: str = env_field("UPS_URL", "")  # a fake's, in tests and `make dev`
    usps_url: str = env_field("USPS_URL", "")

    @model_validator(mode="after")
    def _checks(self) -> Self:
        require_together(
            "UPS_CLIENT_ID", "UPS_CLIENT_SECRET", self.ups_client_id, self.ups_client_secret
        )
        require_together(
            "USPS_CONSUMER_KEY",
            "USPS_CONSUMER_SECRET",
            self.usps_consumer_key,
            self.usps_consumer_secret,
        )
        require_https("UPS_URL", self.ups_url)
        require_https("USPS_URL", self.usps_url)
        return self
