"""Mail, whichever service it's at (IN3a): the hub, what a service provides, and what's kept."""

from themi.mail.actions import install_actions
from themi.mail.emails import Emails
from themi.mail.hub import EmailNotFound, EmailReceived, MailHub
from themi.mail.message import Attachment, Message
from themi.mail.service import (
    AccessLost,
    Can,
    Changes,
    Mailbox,
    MailError,
    MailService,
    NotAnswering,
    PlaceGone,
    SlowDown,
    Started,
)

__all__ = [
    "AccessLost",
    "Attachment",
    "Can",
    "Changes",
    "EmailNotFound",
    "EmailReceived",
    "Emails",
    "MailError",
    "MailHub",
    "MailService",
    "Mailbox",
    "Message",
    "NotAnswering",
    "PlaceGone",
    "SlowDown",
    "Started",
    "install_actions",
]
