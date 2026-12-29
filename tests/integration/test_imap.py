"""IN8a, IN8b: what's particular to IMAP and SMTP. `test_mail_services.py` has what every mail
service must do; these are the poorer servers, the numbering, and signing in."""

from __future__ import annotations

import ssl
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from tests.fakes.imap import Account, FakeMailServer
from tests.fixtures.mail_service import ADDRESS, PASSWORD, raw_message
from themi import clock
from themi.accounts import InvalidValue, LinkedAccount
from themi.mail import AccessLost, NotAnswering, SlowDown
from themi.mail.imap import (
    Encrypted,
    ImapBox,
    ImapService,
    NotTrusted,
    Reach,
    Servers,
    Session,
    Where,
)
from themi.mail.raw import read_raw
from themi.storage.secrets import Secret

NOW = datetime(2026, 10, 21, 17, 0, tzinfo=UTC)


@pytest.fixture
def server() -> Iterator[FakeMailServer]:
    clock.freeze(NOW)
    server = FakeMailServer()
    server.accounts[ADDRESS] = Account(PASSWORD)
    server.start()
    yield server
    server.stop()


def service(server: FakeMailServer, *, short_name: bool = False) -> ImapService:
    return ImapService(
        "icloud", "iCloud", "", Servers("imap.example", "smtp.example"),
        lambda _: Secret(PASSWORD), short_name=short_name, wire=server,
    )  # fmt: skip


def box(server: FakeMailServer, address: str = ADDRESS) -> ImapBox:
    account = LinkedAccount(1, 1, "icloud", address, (), True, NOW)
    return service(server).mailbox(account)


def put(server: FakeMailServer, raw: bytes) -> str:
    account = server.account(ADDRESS)
    return str(Where(account.inbox.numbering, account.deliver(raw), "INBOX"))


# ----- archiving ------------------------------------------------------------------------------


async def test_without_a_move_command_only_that_message_is_cleared_out(
    server: FakeMailServer,
) -> None:
    server.abilities.discard("MOVE")
    account = server.account(ADDRESS)
    other = Where.read(put(server, raw_message("Deleted in their app, not cleared out")))
    account.inbox.messages[other.number].flags.add("\\Deleted")
    message = put(server, raw_message("The bill"))
    after = Where.read(await box(server).archive(message))
    assert after.folder == "Archive" and after.number in account.folders["Archive"].messages
    assert list(account.inbox.messages) == [other.number]


async def test_a_server_that_would_clear_out_other_mail_isnt_asked(server: FakeMailServer) -> None:
    server.abilities -= {"MOVE", "UIDPLUS"}
    message = put(server, raw_message("The bill"))
    with pytest.raises(NotAnswering):
        await box(server).archive(message)
    assert len(server.account(ADDRESS).inbox.messages) == 1


async def test_the_archive_is_found_by_name_or_made(server: FakeMailServer) -> None:
    account = server.account(ADDRESS)
    account.folders["Archive"].marks = "\\HasNoChildren"
    first = Where.read(await box(server).archive(put(server, raw_message("One"))))
    assert first.folder == "Archive"
    del account.folders["Archive"]
    second = Where.read(await box(server).archive(put(server, raw_message("Two"))))
    assert second.folder == "Archive" and len(account.folders["Archive"].messages) == 1


async def test_another_app_moving_it_first_is_archived_all_the_same(
    server: FakeMailServer,
) -> None:
    message = put(server, raw_message("The bill"))
    number = Where.read(message).number
    server.before["LIST"] = lambda: server.account(ADDRESS).moved(number, "Work")
    assert await box(server).archive(message) == message
    assert server.account(ADDRESS).folders["Archive"].messages == {}
    with pytest.raises(NotAnswering):
        await box(server).put_back(message)


async def test_a_renumbered_inbox_never_moves_some_other_message(server: FakeMailServer) -> None:
    message = put(server, raw_message("The bill"))
    server.account(ADDRESS).renumber()
    for change in (box(server).archive, box(server).mark_read):
        with pytest.raises(NotAnswering):
            await change(message)


# ----- sending ----------------------------------------------------------------------------------


def note() -> EmailMessage:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = ADDRESS, "sam@friends.example", "Hi"
    message["Message-ID"] = "<themi-9@example.com>"
    message.set_content("Noon?\n.\nYes")
    return message


@pytest.mark.parametrize("files", [True, False])
async def test_one_copy_goes_in_sent_whoever_puts_it_there(
    server: FakeMailServer, files: bool
) -> None:
    server.files_sent = files
    await box(server).send(note())
    (kept,) = server.account(ADDRESS).folders["Sent Messages"].messages.values()
    assert "\\Seen" in kept.flags and b"<themi-9@example.com>" in kept.raw
    assert len(server.sent) == 1


async def test_a_copy_that_cant_be_kept_doesnt_make_it_unsent(server: FakeMailServer) -> None:
    mailbox = box(server)
    server.before["LIST"] = server.hang_up
    assert await mailbox.send(note()) == ""
    assert len(server.sent) == 1


# ----- signing in ---------------------------------------------------------------------------------


async def test_the_part_before_the_at_is_tried_first_and_the_one_that_works_is_kept(
    server: FakeMailServer,
) -> None:
    mail = service(server, short_name=True)
    mailbox = mail.mailbox(LinkedAccount(1, 1, "icloud", ADDRESS, (), True, NOW))
    await mailbox.start()
    await mail.rest()
    await mailbox.start()
    assert server.sign_ins == ["erin", ADDRESS, ADDRESS]


async def test_one_sign_in_serves_a_whole_poll_and_a_dropped_one_is_opened_again(
    server: FakeMailServer,
) -> None:
    mailbox = box(server)
    message = put(server, raw_message("Hi"))
    await mailbox.start()
    await mailbox.fetch(message)
    assert len(server.sign_ins) == 1
    server.hang_up()
    assert await mailbox.fetch(message) is not None
    assert len(server.sign_ins) == 2


async def test_a_busy_server_isnt_a_wrong_password() -> None:
    from themi.mail.imap import _refused  # pyright: ignore[reportPrivateUsage]

    assert isinstance(_refused("login failed: [AUTHENTICATIONFAILED] no"), AccessLost)
    assert isinstance(_refused("login failed: [UNAVAILABLE] try later"), NotAnswering)
    assert isinstance(_refused("login failed: [LIMIT] LOGIN Rate limit hit"), SlowDown)


async def test_an_error_never_says_what_the_server_said(server: FakeMailServer) -> None:
    server.accounts.clear()
    with pytest.raises(AccessLost) as told:
        await box(server).start()
    assert PASSWORD not in str(told.value) and ADDRESS not in str(told.value)


# ----- reading a message as it was sent ----------------------------------------------------------


def read(raw: bytes) -> object:
    return read_raw(raw, id="1", received_at=NOW, in_inbox=True, unread=True)


def test_headers_in_other_alphabets_and_conversations() -> None:
    message = read_raw(
        b"From: =?utf-8?Q?Garc=C3=ADa=2C_Jos=C3=A9?= <Jose@School.example>\r\n"
        b"To: a@b.example, C <c@d.example>\r\nSubject: =?utf-8?B?Q2Fmw6k=?=\r\n"
        b"Message-ID: <3@x>\r\nReferences: <1@x> <2@x>\r\n\r\nHola",
        id="1", received_at=NOW, in_inbox=True, unread=True,
    )  # fmt: skip
    assert (message.from_address, message.from_name) == ("jose@school.example", "García, José")
    assert message.to == ("a@b.example", "c@d.example")
    assert (message.subject, message.thread_id, message.text) == ("Café", "<1@x>", "Hola")


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\xff\xfe\x00nonsense",
        b"From: <<<@@>\r\nSubject: =?bogus?Q?=ZZ?=\r\nDate: x\r\n\r\n\xff",
        b"From: a@b.example\r\nContent-Type: text/plain; charset=no-such\r\n\r\ncaf\xc3\xa9",
        b"From: a@b.example\r\nContent-Type: multipart/mixed; boundary=x\r\n\r\n--x\r\n",
        b"Message-ID: <[1@x\r\nFrom: \r\nTo: ,,;\r\n\r\nhi",
        b"Content-Type: text/plain\r\nContent-Transfer-Encoding: base64\r\n\r\n%%%",
    ],
)
def test_broken_mail_is_read_as_far_as_it_goes(raw: bytes) -> None:
    assert read(raw) is not None


def test_a_message_attached_to_another_isnt_read_as_its_text() -> None:
    outer = EmailMessage()
    outer["From"], outer["Subject"] = "a@b.example", "Fwd"
    outer.set_content("See below")
    inner = EmailMessage()
    inner["Subject"] = "Secret"
    inner.set_content("Inside")
    outer.add_attachment(inner)
    found = read_raw(outer.as_bytes(), id="1", received_at=NOW, in_inbox=True, unread=True)
    assert found.text == "See below"
    assert [a.mime_type for a in found.attachments] == ["message/rfc822"]


# ----- the connection itself (IN8c) -------------------------------------------------------------


@pytest.fixture
def certified(
    server: FakeMailServer, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> FakeMailServer:
    """The same server, encrypted, with a certificate for "mail.example"."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "mail.example")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
        .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("mail.example")]), False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .sign(key, hashes.SHA256())
    )  # fmt: skip
    pem = tmp_path / "mail.pem"
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + certificate.public_bytes(serialization.Encoding.PEM)
    )  # fmt: skip
    server.encrypt(pem)
    monkeypatch.setattr("themi.mail.imap.tls", lambda: ssl.create_default_context(cafile=str(pem)))
    return server


def reached(server: FakeMailServer, name: str) -> tuple[Session, list[str]]:
    """Through the real connections, to `name`, which the lookup says is this computer."""
    asked: list[str] = []

    def lookup(host: str) -> list[str]:
        asked.append(host)
        return ["127.0.0.1"]

    imap, smtp = server.ports
    servers = Servers(name, name, imap, smtp)
    reach = Reach(lambda: {name}, lookup)
    return Session(Encrypted(), servers, ADDRESS, lambda: Secret(PASSWORD), False, reach), asked


async def test_it_connects_to_the_address_that_was_checked(certified: FakeMailServer) -> None:
    session, asked = reached(certified, "mail.example")  # a name nothing else could find
    put(certified, raw_message("Hello"))
    started = await ImapBox(session).start()
    assert len(started.recent) == 1 and asked == ["mail.example"]
    session.rest()


async def test_a_certificate_for_another_name_gets_no_password(certified: FakeMailServer) -> None:
    session, _ = reached(certified, "other.example")
    with pytest.raises(NotTrusted):
        await ImapBox(session).start()
    assert not certified.sign_ins


async def test_a_server_that_cant_encrypt_gets_no_password(server: FakeMailServer) -> None:
    session, _ = reached(server, "mail.example")
    with pytest.raises(NotAnswering):  # its port isn't 465, so it's asked to turn encryption on
        await ImapBox(session).send(note())
    assert not server.sent


@pytest.mark.parametrize("name", ["", "a b", "https://x.example", "x.example/", "user@x.example"])
def test_a_server_is_only_a_name(name: str) -> None:
    typed = {"imap": name, "smtp": "smtp.example", "imap_port": "993", "smtp_port": "465"}
    with pytest.raises(InvalidValue):
        Servers.read(typed)
