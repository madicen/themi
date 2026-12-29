"""Gmail: the REST client, message parsing, and Gmail as one of the mail services."""

from themi_google.connectors.gmail.client import (
    GmailAuthError,
    GmailClient,
    GmailError,
    HistoryExpired,
    RateLimited,
)
from themi_google.connectors.gmail.parse import parse_message
from themi_google.connectors.gmail.service import RELINK_ALERT, GmailService

__all__ = [
    "RELINK_ALERT",
    "GmailAuthError",
    "GmailClient",
    "GmailError",
    "GmailService",
    "HistoryExpired",
    "RateLimited",
    "parse_message",
]
