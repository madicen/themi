"""PD1: any carrier's tracking number, named as one or held by a tracking link
(`themi_google.tracking`, the Themi Parcel Lookup and Doorstep Plan, "Any carrier").

The emails are shaped like the ones on the Pi on 2026-11-28 (a Shopify shop's "on the way"
for UniUni, Veho and Pitney Bowes; a small shop's 57track link; PayPal's shipment details),
with made-up numbers.
"""

from __future__ import annotations

from themi_google.tracking import Found, as_json, find, from_json

UNIUNI = "UUS6BJ0000000017209"
VEHO = "VHA6DDPPWDQXZG"  # one digit, all capitals: Veho's shape
PITNEY = "00270000000000003080"  # shaped like a USPS 20 whose check digit fails
FIFTY7 = "WS1300000000000078DL"


def test_a_shopify_email_naming_uniuni() -> None:
    text = (
        "One item in your order is on the way. Track your shipment to see the delivery status.\n"
        f"UniUni tracking number: {UNIUNI}\n"
        f"( https://track.flexport.com/{UNIUNI} )\n"
    )
    found = find(text, (), "support@heavys.example")
    assert found == [Found("uniuni", UNIUNI)]
    assert found[0].link == f"https://track.flexport.com/{UNIUNI}"


def test_paypals_label_on_its_own_line() -> None:
    text = f"Shipper\nTracking number\n{UNIUNI}\nShipping status\nShipped"
    assert find(text) == [Found("other", UNIUNI)]


def test_a_number_only_a_tracking_link_holds() -> None:
    text = (
        "They are being shipped via Other to the following address:\n"
        f"( https://track.shipveho.com/#/trackingId/{VEHO} )"
    )
    found = find(text)
    assert found == [Found("shipveho", VEHO)]
    assert found[0].link.endswith(VEHO)


def test_a_label_for_these_items() -> None:
    assert find(f"The tracking number for these items is {VEHO}. Use the link") == [
        Found("other", VEHO)
    ]


def test_pitney_bowes_shaped_like_usps_still_counts_when_named() -> None:
    link = f"https://trackpb.shipment.example/track/{PITNEY}"
    text = f"pitneybowes tracking number: {PITNEY}\n( {link} )"
    found = find(text)
    assert found == [Found("pitneybowes", PITNEY)]
    assert "trackpb" in found[0].link


def test_the_carrier_from_the_links_site_when_the_label_names_none() -> None:
    link = f"http://57track.com/Track/Detail?num={FIFTY7}"
    text = f"Carrier: other\nTracking number: {FIFTY7}\n( {link} )"
    assert find(text) == [Found("57track", FIFTY7)]


def test_a_redirect_is_stored_as_its_target() -> None:
    link = (
        f"https://click.mail.example/ls/click?upn=x&u=https%3A%2F%2Ftrack.flexport.com%2F{UNIUNI}"
    )
    found = find("Track your package", [link])
    assert found == [Found("flexport", UNIUNI)]
    assert found[0].link == f"https://track.flexport.com/{UNIUNI}"


def test_a_mail_services_own_click_link_is_not_a_tracking_page() -> None:
    assert find("Hi", ["https://track.pstmrk.it/3s/shop.example%2FCXT8AB12CD34EF56C6L7/xyz"]) == []
    assert find("Hi", ["https://click.mail.example/track/AB12CD34EF56GH78"]) == []


def test_the_big_carriers_own_pages_add_nothing_beyond_their_patterns() -> None:
    link = "https://informeddelivery.usps.com/trackingV2/digest/click?a=2V7F00AB12CD34EF56GH"
    assert find("Your Daily Digest", [link]) == []


def test_a_link_after_the_label_is_not_a_number() -> None:
    text = "Update #2 Tracking number ( https://www.kickstarter.example/projects/1729000006825/x )"
    assert find(text) == []


def test_order_and_invoice_numbers_after_a_label_are_not_tracking_numbers() -> None:
    assert find("Tracking updates for order 39543M145813") == []
    assert find("Tracking: see invoice INV20261128001") == []


def test_words_after_a_label_are_not_numbers() -> None:
    assert find("The Tracking Info was uploaded by the creator. If it doesn't work, wait") == []


def test_a_known_carriers_bad_check_digit_is_still_dropped() -> None:
    assert find("UPS tracking number: 1Z5R89390357567128") == []
    assert find("FedEx tracking number: 996578788855") == []


def test_a_known_number_wins_over_the_generic_reading() -> None:
    ups = "1Z5R89390357567127"
    found = find(f"Tracking number: {ups}\n( https://track.shop.example/{ups} )")
    assert found == [Found("ups", ups)]
    assert found[0].link == f"https://track.shop.example/{ups}"


def test_stored_with_its_link_and_read_back() -> None:
    found = [Found("uniuni", UNIUNI, f"https://track.flexport.com/{UNIUNI}"), Found("other", VEHO)]
    back = from_json(as_json(found))
    assert back == found and back[0].link == found[0].link
    assert from_json('[{"carrier": "Not A Slug!", "number": "UUS6BJ0000000017209"}]') == []
    assert from_json('[{"carrier": "uniuni", "number": "short"}]') == []
    assert (
        from_json('[{"carrier": "uniuni", "number": "UUS6BJ0000000017209", "link": "ftp://x"}]')[
            0
        ].link
        == ""
    )
