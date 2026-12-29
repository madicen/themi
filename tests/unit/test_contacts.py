"""IN13: a contact read from a card, the same person in two places, and who a name means."""

from __future__ import annotations

import pytest

from tests.fixtures.family import SeededFamily
from themi.accounts import Member
from themi.contacts import Contact, ContactBook, Contacts, ContactsError, matches, merged
from themi.contacts.vcard import read_card


def card(*lines: str) -> str:
    return "\r\n".join(["BEGIN:VCARD", "VERSION:3.0", *lines, "END:VCARD"])


def test_a_card_as_apple_writes_one() -> None:
    read = read_card(card(
        "N:Moss;Julie;;;", "FN:Julie Moss", "NICKNAME:Jules", "ORG:Moss\\, Moss & Co;Sales",
        "item1.TEL;type=CELL;type=pref:+1 303 555 0101",
        'TEL;TYPE="work,voice":tel:+1-303-555-0102',
        "EMAIL;type=INTERNET:julie@exa", " mple.com", "BDAY;X-APPLE-OMIT-YEAR=1604:1604-03-04",
    ))  # fmt: skip
    assert read is not None
    assert read.contact == Contact(
        "Julie Moss", ("+1 303 555 0101", "+1-303-555-0102"), ("julie@example.com",), "4 March"
    )
    assert read.also == ("Jules", "Moss, Moss & Co")


@pytest.mark.parametrize(
    ("said", "words"),
    [("19900304", "4 March 1990"), ("--0304", "4 March"), ("1990-03-04T00:00:00Z", "4 March 1990"),
     ("--0231", ""), ("spring", "")],
)  # fmt: skip
def test_birthdays(said: str, words: str) -> None:
    read = read_card(card("FN:Julie", f"BDAY:{said}"))
    assert read is not None and read.contact.birthday == words


def test_what_isnt_a_person_and_one_named_only_by_parts() -> None:
    assert read_card(card("FN:Book club", "X-ADDRESSBOOKSERVER-KIND:group")) is None
    assert read_card(card("TEL:123")) is None and read_card("nonsense") is None
    only = read_card(card("N:Patel;Asha;;Dr.;"))
    assert only is not None and only.contact.name == "Asha Patel"


def test_a_name_is_matched_by_how_its_words_begin() -> None:
    assert matches("Dr Patel", "Dr. Asha Patel") and matches("jose", "José Ruiz")
    assert matches("jules", "Julie Moss", "Jules")
    assert not matches("lie", "Julie Moss") and not matches("julie park", "Julie Moss")
    assert not matches("...", "Julie Moss")


JULIE = Contact("Julie Moss", ("+1 303 555 0101",))


def test_the_same_person_in_two_books_is_one() -> None:
    other = Contact("julie moss", ("(303) 555-0101", "303 555 0199"), ("j@x.com",), "4 March")
    assert merged([[JULIE], [other]]) == [
        Contact("Julie Moss", ("+1 303 555 0101", "303 555 0199"), ("j@x.com",), "4 March")
    ]
    short = Contact("Julie", ("3035550101",))
    assert merged([[short], [JULIE]]) == [Contact("Julie Moss", ("3035550101",))]


def test_different_people_stay_apart() -> None:
    dad = Contact("Tom Moss", ("+1 303 555 0101",))  # the same phone at home
    assert merged([[JULIE], [dad]]) == [JULIE, dad]
    one, other = Contact("Julie", ("555 0100",)), Contact("Julie", ("555 0200",))
    assert merged([[one], [other]]) == [one, other]
    older, younger = Contact("Sam Lee", birthday="4 March"), Contact("Sam Lee", birthday="9 May")
    assert merged([[older], [younger]]) == [older, younger]
    assert merged([[JULIE, JULIE]]) == [JULIE, JULIE]  # two in one book: their owner's doing


class Book:
    title = "test contacts"

    def __init__(self, *people: Contact, down: bool = False) -> None:
        self.people = list(people)
        self.down = down

    async def search(self, query: str) -> list[Contact]:
        if self.down:
            raise ContactsError("down")
        return self.people


class Source:
    def __init__(self, name: str, *books: ContactBook) -> None:
        self.name = name
        self.kept = list(books)

    def books(self, member: Member) -> list[ContactBook]:
        return self.kept

    def why_not(self, member: Member) -> str:
        return ""


async def test_a_number_is_only_given_when_its_sure(family: SeededFamily) -> None:
    contacts, erin = Contacts(), family.erin
    assert "has no account whose contacts" in contacts.why_not(erin)
    contacts.register(Source("one", Book(JULIE)))
    contacts.register(Source("two", Book(JULIE), Book(Contact("Julie Park"))))
    assert await contacts.number_of(erin, "Julie") == "+1 303 555 0101"
    assert len((await contacts.search(erin, "Julie")).people) == 2
    contacts.register(Source("three", Book(down=True)))
    found = await contacts.search(erin, "Julie")
    assert found.failed == ("test contacts",) and len(found.people) == 2
    assert await contacts.number_of(erin, "Julie") is None  # another Julie may be there
