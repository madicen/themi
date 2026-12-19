"""CR10b1: the Google pack's tool groups (see themi.core.groups)."""

from __future__ import annotations

from themi.core.tools import ToolGroup

EMAIL = ToolGroup(
    name="email",
    description=(
        "inboxes, expected emails, time-sensitive and important senders, the email audit, "
        "parcels on their way"
    ),
    words=(
        "e-?mail|inbox|gmail|sender|expect|bill|statement|confirmation|unsubscribe|au"
        "dit|time.sensitive|archive|noise|junk|spam|mark(?:ed)? (?:as )?read|forward|p"
        "arcel|package|deliver|shipp|tracking|my order"
        "|(?:never|ever|isn'?t|not|medium|low|high) urgen(?:t|cy)"
        # F81c: a sender that's never urgent; EV3: "mail from the school", "did the box come yet?"
        "|\\bmail from|eye out for|(?:come|arrived?|here|shown up) yet"
        "|has (?:the|my|our) .{1,30} (?:come|arrived)"
    ),
    examples=(
        "Is there anything in my inbox I should see?",
        "Archive the promotional emails",
        "Get rid of the newsletters in my inbox",
        "Mail from my accountant is always urgent",
        "Treat the store emails as low priority",
        "Don't archive that email from the landlord",
        "I'm waiting for a package tracking email",
        "Which emails are you watching for?",
        "Forget about the receipt email, it came",
        "Start watching my personal inbox too",
        "Let's sort out which senders matter",
        "Any unread emails that need a reply?",
        "Forward that email to Erin",
        "Send this email to jenn@example.com",
        "Can Michael see the email from the HOA?",
        "Where's my Chewy order?",
        "Did the package come yet?",
    ),
    tools=(
        "expect_email",
        "list_expected_emails",
        "forget_expected_email",
        "set_urgent_senders",
        "set_inbox_watched",
        "inbox_setup",
        "keep_email",
        "start_email_audit",
        "set_sender_levels",
        "archive_noise_emails",
        "forward_email",
        "parcel_status",
    ),
    order=70,
)
