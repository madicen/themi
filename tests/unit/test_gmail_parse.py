import base64
from datetime import UTC, datetime

from themi.mail.message import MAX_BODY, html_to_text
from themi_google.connectors.gmail.parse import parse_message


def b64(text: str, encoding: str = "utf-8") -> str:
    return base64.urlsafe_b64encode(text.encode(encoding)).decode().rstrip("=")


HEADERS = [
    {"name": "From", "value": '"Pacific Gas" <Billing@PGE.example>'},
    {"name": "To", "value": "erin@gmail.com, Husband <him@gmail.com>"},
    {"name": "Cc", "value": "rentals@example.com"},
    {"name": "Subject", "value": "Your bill is ready"},
    {"name": "Message-ID", "value": "<abc123@pge.example>"},
]


def message(payload: dict, **extra) -> dict:
    return {
        "id": "m1",
        "threadId": "t1",
        "labelIds": ["INBOX", "UNREAD"],
        "snippet": "Your bill",
        "internalDate": "1792900000000",
        "payload": {"headers": HEADERS, **payload},
        **extra,
    }


def test_headers_and_dates() -> None:
    parsed = parse_message(message({"mimeType": "text/plain", "body": {"data": b64("Hi")}}))
    assert (parsed.from_name, parsed.from_address) == ("Pacific Gas", "billing@pge.example")
    assert parsed.to == ("erin@gmail.com", "him@gmail.com", "rentals@example.com")
    assert parsed.subject == "Your bill is ready"
    assert parsed.message_id_header == "<abc123@pge.example>"
    assert parsed.received_at == datetime.fromtimestamp(1792900000, UTC)
    assert parsed.in_inbox and parsed.unread and parsed.tab == "" and parsed.thread_id == "t1"


def test_plain_text_is_preferred_over_html() -> None:
    parsed = parse_message(
        message(
            {
                "mimeType": "multipart/alternative",
                "parts": [
                    {"mimeType": "text/plain", "body": {"data": b64("Amount due: $84.20")}},
                    {"mimeType": "text/html", "body": {"data": b64("<p>HTML version</p>")}},
                ],
            }
        )
    )
    assert parsed.text == "Amount due: $84.20"


def test_html_only_mail_is_stripped_to_text() -> None:
    html = (
        "<html><head><title>x</title><style>p{color:red}</style></head><body>"
        "<p>Hello&nbsp;Erin,</p><div>Your <b>order</b> shipped &amp; arrives Friday.</div>"
        "<script>alert('hi')</script><ul><li>Cat food</li><li>Rice</li></ul></body></html>"
    )
    parsed = parse_message(message({"mimeType": "text/html", "body": {"data": b64(html)}}))
    assert parsed.text == "Hello Erin,\n\nYour order shipped & arrives Friday.\n\nCat food\n\nRice"
    assert "alert" not in parsed.text and "color" not in parsed.text


def test_attachments_are_listed_not_downloaded() -> None:
    parsed = parse_message(
        message(
            {
                "mimeType": "multipart/mixed",
                "parts": [
                    {"mimeType": "text/plain", "body": {"data": b64("See attached.")}},
                    {
                        "mimeType": "application/pdf",
                        "filename": "lease.pdf",
                        "body": {"attachmentId": "a1", "size": 48213},
                    },
                ],
            }
        )
    )
    assert parsed.text == "See attached."
    ((attachment),) = parsed.attachments
    assert (attachment.filename, attachment.mime_type, attachment.size) == (
        "lease.pdf",
        "application/pdf",
        48213,
    )


def test_charsets_and_broken_data() -> None:
    latin = {
        "mimeType": "text/plain",
        "headers": [{"name": "Content-Type", "value": 'text/plain; charset="iso-8859-1"'}],
        "body": {"data": b64("Café crème", "iso-8859-1")},
    }
    assert parse_message(message(latin)).text == "Café crème"
    broken = {"mimeType": "text/plain", "body": {"data": "!!!not base64"}}
    assert parse_message(message(broken)).text == ""


def test_bodies_are_capped() -> None:
    huge = "word " * (MAX_BODY // 2)
    parsed = parse_message(message({"mimeType": "text/plain", "body": {"data": b64(huge)}}))
    assert len(parsed.text) == MAX_BODY


def test_html_to_text_keeps_line_structure() -> None:
    assert html_to_text("a<br>b<p>c</p>") == "a\nb\nc"


def test_a_plain_part_unlike_the_snippet_gives_way_to_the_html() -> None:
    """F24c, bug #134: the plain part said autopay was cancelled; the HTML the reader saw,
    and Gmail's snippet, said it was scheduled. As in the real one, the plain part has two
    of the snippet's four words ("your", "automatically")."""
    parsed = parse_message(
        message(
            {
                "mimeType": "multipart/alternative",
                "parts": [
                    {
                        "mimeType": "text/plain",
                        "body": {
                            "data": b64(
                                "Future payments won't be made automatically. Hi Erin, "
                                "You've cancelled autopay for your card."
                            )
                        },
                    },
                    {
                        "mimeType": "text/html",
                        "body": {
                            "data": b64(
                                "<p>We'll process your payment automatically.</p>"
                                "<p>Your autopay of $120.00 is scheduled for 11/13.</p>"
                            )
                        },
                    },
                ],
            },
            snippet="We&#39;ll process your payment automatically. ͏ ‌",
        )
    )
    assert "scheduled for 11/13" in parsed.text and "cancelled" not in parsed.text


def test_a_plain_part_like_the_snippet_is_kept() -> None:
    parsed = parse_message(
        message(
            {
                "mimeType": "multipart/alternative",
                "parts": [
                    {"mimeType": "text/plain", "body": {"data": b64("Your bill of $84 is due.")}},
                    {"mimeType": "text/html", "body": {"data": b64("<p>HTML version</p>")}},
                ],
            },
            snippet="Your bill of $84 is due Friday",
        )
    )
    assert parsed.text == "Your bill of $84 is due."


# ----- PT1: tracking numbers --------------------------------------------------------------


def test_tracking_numbers_from_the_html_links_even_when_plain_text_is_the_body() -> None:
    from themi.mail.tracking import Found

    link = "https://click.shop.example/c?u=https%3A%2F%2Fwww.ups.com%2Ftrack%3Ftracknum%3D1Z5R89390357567127"
    parsed = parse_message(
        message(
            {
                "mimeType": "multipart/alternative",
                "parts": [
                    {"mimeType": "text/plain", "body": {"data": b64("Your order shipped.")}},
                    {
                        "mimeType": "text/html",
                        "body": {
                            "data": b64(f'<p>Your order shipped. <a href="{link}">Track</a></p>')
                        },
                    },
                ],
            }
        )
    )
    assert parsed.tracking == (Found("ups", "1Z5R89390357567127"),)
    assert "click.shop.example" not in parsed.text


def test_tracking_numbers_past_the_body_cap_are_found() -> None:
    from themi.mail.tracking import Found

    text = "x\n" * MAX_BODY + "Tracking number: 9400111206206406260787"
    parsed = parse_message(message({"mimeType": "text/plain", "body": {"data": b64(text)}}))
    assert len(parsed.text) == MAX_BODY
    assert parsed.tracking == (Found("usps", "9400111206206406260787"),)


def test_no_tracking_numbers_in_an_ordinary_email() -> None:
    parsed = parse_message(message({"mimeType": "text/plain", "body": {"data": b64("Hi")}}))
    assert parsed.tracking == ()
