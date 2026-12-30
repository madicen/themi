"""AP8b: what's encrypted for a phone, and where it may be sent."""

from __future__ import annotations

import json

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from tests.fakes.push_server import Browser
from themi.outside import KeptHome, guard
from themi.standard.web_chat_push import (
    RECORD,
    b64,
    device_name,
    encrypt,
    known_server,
    payload,
    read_address,
    unb64,
)


def private(text: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(unb64(text), "big"), ec.SECP256R1())


def test_the_rfcs_own_example() -> None:
    """RFC 8291, section 5 and appendix A."""
    made = encrypt(
        b"When I grow up, I want to be a watermelon",
        unb64(
            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
        ),
        unb64("BTBZMqHH6r4Tts7J_aSIgg"),
        own=private("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"),
        salt=unb64("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    # the appendix gives the header and the ciphertext apart
    assert made == unb64(
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLoc"
        "InmYWAmS6TlzAC8wEqKK6PBru3jl7A8"
    ) + unb64("8pfeW0KbunFT06SuDKoJH9Ql87S1QUrdirN6GcG7sFz1y1sqLgVi1VhjVkHsUoEsbI_0LpXMuGvnzQ")


@pytest.mark.parametrize("letter", ["a", "é", "🦎", '"', "\n"])
def test_a_long_message_is_cut_short_to_fit(letter: str) -> None:
    phone = Browser("https://web.push.apple.com/x")
    made = payload(7, letter * 9_000)
    form = phone.form()
    body = encrypt(made, unb64(form["key"]), phone.auth)
    assert len(body) <= RECORD
    said = json.loads(phone.read(body))
    assert said["body"].endswith("…") and said["url"] == "/chat#m7"
    assert json.loads(payload(7, "Take your pill"))["body"] == "Take your pill"


@pytest.mark.parametrize(
    ("url", "known"),
    [
        ("https://web.push.apple.com/QGk", True),
        ("https://fcm.googleapis.com/fcm/send/abc", True),
        ("https://updates.push.services.mozilla.com/wpush/v2/abc", True),
        ("https://wns2-par02p.notify.windows.com/w/?token=abc", True),
        ("http://web.push.apple.com/QGk", False),
        ("https://web.push.apple.com:8443/QGk", False),
        ("https://web.push.apple.com.evil.example/QGk", False),
        ("https://evilpush.apple.com/QGk", False),
        ("https://user@fcm.googleapis.com/x", False),
        ("https://192.168.1.1/admin", False),
        ("https://localhost/", False),
        ("", False),
    ],
)
def test_only_the_browsers_push_servers_are_sent_to(url: str, known: bool) -> None:
    assert known_server(url) is known
    form = {**Browser(url).form()}
    assert (read_address(form["url"], form["key"], form["auth"]) is not None) is known


def test_keys_that_arent_keys_are_refused() -> None:
    good = Browser("https://web.push.apple.com/x").form()
    assert read_address(good["url"], "nope", good["auth"]) is None
    assert read_address(good["url"], b64(b"\x04" + b"\x01" * 64), good["auth"]) is None
    assert read_address(good["url"], good["key"], b64(b"short")) is None


def test_what_a_phone_is_called() -> None:
    assert device_name("Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X)") == "iPhone"
    assert device_name("Mozilla/5.0 (Linux; Android 16; Pixel 9)") == "Android"
    assert device_name("") == "A browser"


def test_private_lets_out_only_the_push_and_only_meanwhile() -> None:
    guard.start()
    try:
        with guard.letting_out("web.push.apple.com"):
            guard._name("web.push.apple.com")
            guard._address("17.0.0.1")
            with pytest.raises(KeptHome):
                guard._name("example.org")
        with pytest.raises(KeptHome):
            guard._name("web.push.apple.com")
        with pytest.raises(KeptHome):
            guard._address("17.0.0.1")
    finally:
        guard.stop()
