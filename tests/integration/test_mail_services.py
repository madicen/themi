"""IN1: what every mail service must do, run on each one in `tests/fixtures/mail_service.py`.

A test for something a service may not be able to do asks `mail.can` first, and is skipped
by that, never by the service's name.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage

import pytest

from tests.fixtures.mail_service import ADDRESS, SERVICES, Mail
from themi import clock
from themi.mail import AccessLost, NotAnswering, PlaceGone, SlowDown


@pytest.fixture(params=sorted(SERVICES))
async def mail(request: pytest.FixtureRequest) -> Mail:
    clock.freeze(datetime(2026, 10, 21, 17, 0, tzinfo=UTC))
    return await SERVICES[request.param](request)


def needs(able: bool) -> None:
    if not able:
        pytest.skip("this service says it can't")


# ----- starting, and what's changed since ---------------------------------------------------


async def test_starting_gives_the_inboxs_recent_mail_oldest_first(mail: Mail) -> None:
    mail.arrives("Last month", age=timedelta(days=30))
    monday = mail.arrives("Monday", age=timedelta(days=2))
    today = mail.arrives("Today")
    mail.arrives("Filed by a rule", filed=True)
    ids = (await mail.box.start()).recent
    assert ids == [monday, today]


async def test_only_whats_new_since_a_place_and_a_place_can_be_used_again(
    mail: Mail,
) -> None:
    mail.arrives("Before")
    place = (await mail.box.start()).place
    assert (await mail.box.changes(place)).new == []

    first, second = mail.arrives("First"), mail.arrives("Second")
    changes = await mail.box.changes(place)
    assert changes.new == [first, second] and changes.handled == []
    assert (await mail.box.changes(place)).new == [first, second]  # a stop before it was kept
    assert (await mail.box.changes(changes.place)).new == []


async def test_a_lot_of_new_mail_all_comes(mail: Mail) -> None:
    place = (await mail.box.start()).place
    ids = [mail.arrives(f"Number {n}") for n in range(120)]
    assert (await mail.box.changes(place)).new == ids


async def test_mail_that_never_reached_the_inbox_isnt_new(mail: Mail) -> None:
    place = (await mail.box.start()).place
    mail.arrives("Filed by a rule", filed=True)
    assert (await mail.box.changes(place)).new == []


@pytest.mark.parametrize("how", ["read", "archived", "deleted"])
async def test_mail_the_person_dealt_with_themselves(mail: Mail, how: str) -> None:
    message = mail.arrives("The bill")
    place = (await mail.box.start()).place
    mail.by_hand(message, how)
    said = how if how != "deleted" or mail.can.tells_deleted else "archived"
    assert (await mail.box.changes(place)).handled == [(message, said)]


async def test_a_place_thats_no_longer_valid_says_so_and_starting_again_works(
    mail: Mail,
) -> None:
    mail.arrives("Before")
    place = (await mail.box.start()).place
    mail.forgets_places()
    mail.arrives("After")
    with pytest.raises(PlaceGone):
        await mail.box.changes(place)
    started = await mail.box.start()
    assert len(started.recent) == 2
    assert (await mail.box.changes(started.place)).new == []


# ----- reading one ----------------------------------------------------------------------------


async def test_a_message_as_themi_reads_it_and_reading_doesnt_mark_it_read(
    mail: Mail,
) -> None:
    message = mail.arrives(
        "Your statement",
        "It's ready.\n\nThe Bank",
        sender='"The Bank" <Alerts@Bank.example>',
        attachments=(("statement.pdf", "application/pdf", 1200),),
    )
    read = await mail.box.fetch(message)
    assert read is not None
    assert (read.from_address, read.from_name) == ("alerts@bank.example", "The Bank")
    assert read.to == (ADDRESS,) and read.subject == "Your statement"
    assert read.text == "It's ready.\n\nThe Bank"
    (attached,) = read.attachments
    assert (attached.filename, attached.size) == ("statement.pdf", 1200)
    assert read.message_id_header.startswith("<") and read.message_id_header.endswith(">")
    assert read.in_inbox and read.unread and not read.tab
    assert mail.state(message) == (True, True)


async def test_a_message_that_is_only_html_is_read_as_text(mail: Mail) -> None:
    message = mail.arrives(
        "Sale",
        None,
        html="<style>p {top: 0}</style><p>Half price</p><p>Ends <b>Friday</b> &amp; no more</p>",
    )
    read = await mail.box.fetch(message)
    assert read is not None
    assert read.text.split() == "Half price Ends Friday & no more".split()


async def test_mail_in_another_tab_isnt_in_the_main_inbox(mail: Mail) -> None:
    needs(bool(mail.can.tabs))
    read = await mail.box.fetch(mail.arrives("Offers", tab=True))
    assert read is not None and read.in_inbox and read.tab in mail.can.tabs


async def test_the_original_has_its_headers_and_its_attachments(mail: Mail) -> None:
    message = mail.arrives("Forms", "Attached.", attachments=(("form.pdf", "application/pdf", 90),))
    raw = await mail.box.original(message)
    assert raw is not None
    original = message_from_bytes(raw, policy=policy.default)
    assert isinstance(original, EmailMessage)
    assert original["Subject"] == "Forms" and "alerts@bank.example" in original["From"]
    (attached,) = original.iter_attachments()
    assert attached.get_filename() == "form.pdf"
    assert len(attached.get_payload(decode=True)) == 90  # type: ignore[arg-type]
    assert mail.state(message) == (True, True)


async def test_a_message_thats_gone_is_nothing_not_an_error(mail: Mail) -> None:
    message = mail.arrives("Gone")
    mail.by_hand(message, "deleted")
    assert await mail.box.fetch(message) is None
    assert await mail.box.original(message) is None


# ----- changing ---------------------------------------------------------------------------------


async def test_marking_read_is_safe_to_repeat(mail: Mail) -> None:
    message = mail.arrives("Hi")
    await mail.box.mark_read(message)
    await mail.box.mark_read(message)
    assert mail.state(message) == (True, False)


async def test_archiving_and_putting_back(mail: Mail) -> None:
    message = mail.arrives("Hi")
    archived = await mail.box.archive(message)
    assert mail.state(archived) == (False, True)  # archived isn't read
    if mail.can.keeps_id:
        assert archived == message
    read = await mail.box.fetch(archived)
    assert read is not None and not read.in_inbox
    back = await mail.box.put_back(archived)
    assert mail.state(back) == (True, True)
    assert await mail.box.archive(await mail.box.archive(back))  # twice is as good as once


async def test_a_label_is_made_once_and_used_again(mail: Mail) -> None:
    needs(mail.can.labels)
    first, second = mail.arrives("One"), mail.arrives("Two")
    await mail.box.label(first, "School")
    await mail.box.label(second, "School")
    assert mail.labels_on(first) == mail.labels_on(second) == ["School"]
    assert mail.state(first) == (True, True)


async def test_sending_a_reply_keeps_what_themi_wrote(mail: Mail) -> None:
    needs(mail.can.sends)
    message = mail.arrives("Lunch?")
    read = await mail.box.fetch(message)
    assert read is not None
    reply = EmailMessage()
    reply["From"], reply["To"], reply["Subject"] = ADDRESS, "sam@friends.example", "Re: Lunch?"
    reply["Message-ID"] = "<themi-1@example.com>"
    reply["In-Reply-To"] = reply["References"] = read.message_id_header
    reply.set_content("Yes! Noon?")
    await mail.box.send(reply, read.thread_id)
    (sent,) = mail.sent()
    assert sent["body"] == "Yes! Noon?"
    assert sent["headers"]["To"] == "sam@friends.example"
    assert sent["headers"]["In-Reply-To"] == read.message_id_header
    assert sent["headers"]["Message-ID"] == "<themi-1@example.com>"


async def test_a_sent_message_is_found_by_its_message_id(mail: Mail) -> None:
    needs(mail.can.finds_sent)
    note = EmailMessage()
    note["From"], note["To"], note["Subject"] = ADDRESS, "sam@friends.example", "Hello"
    note["Message-ID"] = "<themi-2@example.com>"
    note.set_content("Hi")
    assert not await mail.box.has_sent("<themi-2@example.com>")
    await mail.box.send(note)
    assert await mail.box.has_sent("<themi-2@example.com>")
    assert not await mail.box.has_sent("<themi-3@example.com>")


async def test_what_themi_sends_isnt_new_mail(mail: Mail) -> None:
    needs(mail.can.sends)
    place = (await mail.box.start()).place
    note = EmailMessage()
    note["From"], note["To"], note["Subject"] = ADDRESS, "sam@friends.example", "Hello"
    note.set_content("Hi")
    await mail.box.send(note)
    assert (await mail.box.changes(place)).new == []


async def test_a_link_opens_that_message(mail: Mail) -> None:
    needs(mail.can.web_link)
    first, second = mail.arrives("One"), mail.arrives("Two")

    async def link(message_id: str) -> str | None:
        read = await mail.box.fetch(message_id)
        assert read is not None
        return read.web_link or mail.box.link(message_id)

    opens = await link(first)
    assert opens is not None and opens.startswith("https://") and opens != await link(second)


# ----- when it goes wrong -----------------------------------------------------------------


async def test_being_told_to_slow_down_says_for_how_long(mail: Mail) -> None:
    place = (await mail.box.start()).place
    seconds = mail.says_slow_down(120)
    with pytest.raises(SlowDown) as told:
        await mail.box.changes(place)
    assert told.value.seconds == seconds
    assert (await mail.box.changes(place)).new == []  # and it's fine after


async def test_not_answering_isnt_the_same_as_losing_access(mail: Mail) -> None:
    message = mail.arrives("Hi")
    place = (await mail.box.start()).place
    mail.breaks()
    with pytest.raises(NotAnswering):
        await mail.box.changes(place)
    with pytest.raises(NotAnswering):
        await mail.box.fetch(message)
    with pytest.raises(NotAnswering):
        await mail.box.archive(message)
    assert mail.state(message) == (True, True)


async def test_a_refused_sign_in_is_lost_access(mail: Mail) -> None:
    message = mail.arrives("Hi")
    place = (await mail.box.start()).place
    mail.refuses()
    with pytest.raises(AccessLost):
        await mail.box.changes(place)
    with pytest.raises(AccessLost):
        await mail.box.mark_read(message)
