"""Website sign-in: one-time links and server-side sessions.

- A login link is single-use and expires after 10 minutes. Opening it shows a
  Continue button; only pressing that signs you in. Telegram fetches link
  previews, and a plain GET that signed people in would burn the link.
- Sessions live in the database; the cookie only carries a random token
  (HttpOnly, SameSite=Lax, Secure when the site is served over HTTPS).
- Every session has its own CSRF token, which every POST must echo back.
- AP4: a visit is a session on a shared screen. It ends after a few minutes without a touch,
  and using it doesn't put that off (`themi.web.visits`).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from themi import clock
from themi.accounts import AccountStore, Member, Role
from themi.localtime import to_utc_iso

LINK_TTL = timedelta(minutes=10)
SESSION_TTL = timedelta(days=30)
COOKIE_NAME = "themi_session"
VISIT_IDLE = timedelta(minutes=3)
VISIT_LONGEST = timedelta(hours=1)
VISIT_KEPT = timedelta(days=1)  # an ended visit still knows where its screen goes back to
VISIT = "visit."  # what a visit's cookie begins with


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Visit:
    """AP4: where this session is, and what it opens. The times are in seconds."""

    where: str  # the screen, in words: "Wall"
    back: str  # the page the screen goes back to
    idle: int  # how long without a touch; 0: touches don't matter
    left: int
    longest: int  # what's left at most, however much it's touched
    only: str = ""  # the one part of the site it opens; "" for the website


@dataclass(frozen=True)
class Session:
    member: Member
    csrf_token: str
    expires_at: datetime
    signed_in_at: datetime | None = None  # SP5: when this session began
    visit: Visit | None = None  # AP4


class WebAuth:
    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self.db = store.db

    # ----- login links --------------------------------------------------------

    def create_link_token(self, member: Member) -> str:
        token = secrets.token_urlsafe(32)
        now = clock.now()
        self.db.execute(
            "INSERT INTO login_links (token_hash, member_id, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (_hash(token), member.id, to_utc_iso(now), to_utc_iso(now + LINK_TTL)),
        )
        return token

    def link_is_valid(self, token: str) -> bool:
        row = self.db.one(
            "SELECT expires_at FROM login_links WHERE token_hash = ? AND used_at IS NULL",
            (_hash(token),),
        )
        return row is not None and datetime.fromisoformat(row["expires_at"]) > clock.now()

    def consume_link(self, token: str) -> Member | None:
        """Use a link once. Returns its member, or None if it's unknown, used or expired."""
        now = clock.now()
        with self.db.transaction():
            row = self.db.one(
                "SELECT member_id, expires_at FROM login_links "
                "WHERE token_hash = ? AND used_at IS NULL",
                (_hash(token),),
            )
            if row is None or datetime.fromisoformat(row["expires_at"]) <= now:
                return None
            self.db.execute(
                "UPDATE login_links SET used_at = ? WHERE token_hash = ?",
                (to_utc_iso(now), _hash(token)),
            )
        return self.store.get_member(row["member_id"])

    # ----- sessions -------------------------------------------------------------

    def start_session(self, member: Member) -> str:
        """Returns the cookie value."""
        token = secrets.token_urlsafe(32)
        now = clock.now()
        self.db.execute(
            "INSERT INTO web_sessions (token_hash, member_id, csrf_token, created_at, "
            "last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                _hash(token),
                member.id,
                secrets.token_urlsafe(24),
                to_utc_iso(now),
                to_utc_iso(now),
                to_utc_iso(now + SESSION_TTL),
            ),
        )
        return token

    def session(self, cookie: str | None) -> Session | None:
        if not cookie:
            return None
        row = self.db.one("SELECT * FROM web_sessions WHERE token_hash = ?", (_hash(cookie),))
        if row is None:
            return None
        expires = datetime.fromisoformat(row["expires_at"])
        now = clock.now()
        if row["visit_where"] is not None:
            return self._visiting(row, expires, now) if now < expires else None
        if expires <= now:
            self.db.execute("DELETE FROM web_sessions WHERE token_hash = ?", (_hash(cookie),))
            return None
        # Sliding expiry: an active session stays signed in.
        new_expiry = now + SESSION_TTL
        self.db.execute(
            "UPDATE web_sessions SET last_seen_at = ?, expires_at = ? WHERE token_hash = ?",
            (to_utc_iso(now), to_utc_iso(new_expiry), _hash(cookie)),
        )
        return Session(
            self.store.get_member(row["member_id"]),
            row["csrf_token"],
            new_expiry,
            datetime.fromisoformat(row["created_at"]),
        )

    def end_session(self, cookie: str | None) -> None:
        if not cookie:
            return
        if cookie.startswith(VISIT):
            self.db.execute(
                "UPDATE web_sessions SET expires_at = MIN(expires_at, ?) WHERE token_hash = ?",
                (to_utc_iso(clock.now()), _hash(cookie)),
            )
        else:
            self.db.execute("DELETE FROM web_sessions WHERE token_hash = ?", (_hash(cookie),))

    # ----- visits (AP4) -----------------------------------------------------------

    def start_visit(
        self,
        member: Member,
        where: str,
        key: str,
        back: str,
        *,
        idle: timedelta = VISIT_IDLE,
        longest: timedelta = VISIT_LONGEST,
        only: str = "",
    ) -> str:
        """`member`'s own website on the shared screen `key`, for its cookie. It ends after
        `idle` without a touch (none: touches don't matter) and after `longest` whatever
        happens. Any visit there before it ends now."""
        token = VISIT + secrets.token_urlsafe(32)
        now = clock.now()
        with self.db.transaction():
            self.end_visits(key)
            self.db.execute(
                "DELETE FROM web_sessions WHERE visit_where IS NOT NULL AND expires_at < ?",
                (to_utc_iso(now - VISIT_KEPT),),
            )
            self.db.execute(
                "INSERT INTO web_sessions (token_hash, member_id, csrf_token, created_at, "
                "last_seen_at, expires_at, visit_where, visit_key, visit_back, visit_idle, "
                "visit_until, visit_only) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _hash(token),
                    member.id,
                    secrets.token_urlsafe(24),
                    to_utc_iso(now),
                    to_utc_iso(now),
                    to_utc_iso(now + (min(idle, longest) if idle else longest)),
                    where,
                    key,
                    back,
                    int(idle.total_seconds()),
                    to_utc_iso(now + longest),
                    only,
                ),
            )
        return token

    def _visiting(self, row: dict, expires: datetime, now: datetime) -> Session:
        until = datetime.fromisoformat(row["visit_until"])
        return Session(
            # Nobody is an admin on a shared screen: every page asks the member's role.
            replace(self.store.get_member(row["member_id"]), role=Role.MEMBER),
            row["csrf_token"],
            expires,
            datetime.fromisoformat(row["created_at"]),
            Visit(
                row["visit_where"],
                row["visit_back"],
                row["visit_idle"],
                int((expires - now).total_seconds()),
                int((until - now).total_seconds()),
                row["visit_only"],
            ),
        )

    def keep_visiting(self, cookie: str | None) -> None:
        """A touch: the visit's idle time starts again. One that has ended stays ended."""
        if not cookie or not cookie.startswith(VISIT):
            return
        now = clock.now()
        row = self.db.one("SELECT * FROM web_sessions WHERE token_hash = ?", (_hash(cookie),))
        if row is None or not row["visit_idle"]:
            return
        if datetime.fromisoformat(row["expires_at"]) <= now:
            return
        end = min(
            now + timedelta(seconds=row["visit_idle"]), datetime.fromisoformat(row["visit_until"])
        )
        self.db.execute(
            "UPDATE web_sessions SET last_seen_at = ?, expires_at = ? WHERE token_hash = ?",
            (to_utc_iso(now), to_utc_iso(end), _hash(cookie)),
        )

    def end_visits(self, key: str, *, only: str | None = None) -> None:
        """End the visits on the screen `key`: all of them, or those to one part (`only`)."""
        self.db.execute(
            "UPDATE web_sessions SET expires_at = MIN(expires_at, ?) WHERE visit_key = ? "
            "AND (? IS NULL OR visit_only = ?)",
            (to_utc_iso(clock.now()), key, only, only),
        )

    def visitor(self, key: str, only: str) -> Member | None:
        """Whose visit to the part `only` is open on the screen `key`."""
        member_id = self.db.scalar(
            "SELECT member_id FROM web_sessions WHERE visit_key = ? AND visit_only = ? "
            "AND expires_at > ?",
            (key, only, to_utc_iso(clock.now())),
        )
        return self.store.get_member(member_id) if member_id is not None else None

    def visiting(self, member_id: int, only: str) -> bool:
        """Whether they have a visit to the part `only` open on some screen."""
        return bool(
            self.db.scalar(
                "SELECT 1 FROM web_sessions WHERE member_id = ? AND visit_only = ? "
                "AND visit_where IS NOT NULL AND expires_at > ? LIMIT 1",
                (member_id, only, to_utc_iso(clock.now())),
            )
        )

    def visit_back(self, cookie: str | None) -> str | None:
        """Where a visit's screen goes back to, also once the visit has ended; None for a
        cookie that isn't a visit's."""
        if not cookie or not cookie.startswith(VISIT):
            return None
        return self.db.scalar(
            "SELECT visit_back FROM web_sessions WHERE token_hash = ?", (_hash(cookie),)
        )

    @staticmethod
    def csrf_ok(session: Session, submitted: str | None) -> bool:
        return bool(submitted) and hmac.compare_digest(session.csrf_token, submitted or "")
