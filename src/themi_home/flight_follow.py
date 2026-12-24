"""FL1: following a flight, and the one message that says Themi is (the Themi Flights Plan,
"Finding flights" and "When Themi speaks").

"Mom's on UA 1532 Thursday, can you get her?" is `follow_flight`: the flight, the day in
their words (worked out here, never by the model), who flies, the use and who drives.
Themi asks the source once, follows the operating flight of a codeshare, and sends
`flight_watching` to whoever it's for, with buttons that change it: a checked bag or
carry-on only, someone else is getting her (who, from the household), not a pickup.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from typing import Any

from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.connectors.airports import AIRPORTS
from themi.connectors.flights import Reading, Route
from themi.core.services import Services
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, tool
from themi.localtime import time_words
from themi_home import keys
from themi_home.flight_book import (
    LEG_ASKED,
    PROBLEM,
    ROUTED,
    Flight,
    Flights,
    Found,
    Traveller,
    Use,
    flight_number,
    spaced,
)
from themi_home.flight_times import gate_time
from themi_home.trips import day_words, trip_day

BUTTON = "flight"
WATCHING = "flight_watching"
# F112a: why a flight has no times, by what stopped the look
NO_TIMES = {
    "failed": "the flight service didn't answer",
    "calls": "this month's flight lookups are used up",
    "unknown": "the flight service doesn't know that number",
    "doubt": "what the flight service said can't be right",
    "other": "the flight service only has the number's other flight",
    "leg": "I need to know which of its flights it is",
    "day": "the flight service has nothing for that day",
}
NEXT_LOOK = "Themi looks again from the day before the flight; say so if they ask."
ME = frozenset({"me", "i", "myself"})
WE = frozenset({"we", "us", "both", "both of us", "everyone", "all of us"})


class FlightWords:
    """What Themi says about a flight, in code: every time from the reading."""

    def __init__(self, flights: Flights) -> None:
        self.flights = flights
        # FL3: what a move means for the driver ("so leaving around 4:35 works..."), each
        # (flight, listener) -> words or ""
        self.after_move: list[Callable[[Flight, Member | None], str]] = []
        # FL3: the pickup's own lines after the gate time ("With a checked bag she'd be out
        # around 4:25, so leaving at 3:40..."), each (flight) -> words or "".
        self.after_gate: list[Callable[[Flight], str]] = []

    def clock(self, moment: Any) -> str:
        return time_words(self.flights.local(moment).time()) if moment else ""

    def who(self, flight: Flight, listener: Member | None = None) -> str:
        names = []
        for t in flight.travellers:
            if listener is not None and t.member_id == listener.id:
                names.append("you")
            else:
                names.append(t.name)
        return _and(names) or "them"

    def flying(self, flight: Flight, listener: Member | None = None) -> str:
        """ "you're", "you and Husband are", "Mom's": who's on the flight."""
        who = self.who(flight, listener)
        if who == "you":
            return "you're"
        return f"{who} are" if len(flight.travellers) > 1 else f"{who}'s"

    def route(self, reading: Reading | None) -> str:
        if reading is None:
            return ""
        start = reading.dep_city or reading.dep_iata
        end = reading.arr_city or reading.arr_iata
        return f"{start} to {end}" if start and end else ""

    def number(self, flight: Flight) -> str:
        if flight.codeshare:
            return f"{spaced(flight.number)} (flown as {spaced(flight.operating)})"
        return spaced(flight.number)

    def watching(self, flight: Flight, listener: Member | None = None) -> str:
        """The confirmation: who, the flight and route, the day, and its first time."""
        today = self.flights.today()
        reading = flight.reading
        route = self.route(reading)
        opening = {
            "pickup": f"Got it: {self.flying(flight, listener)} on {self.number(flight)}",
            "dropoff": f"Got it: dropping {self.who(flight, listener)} off for "
            f"{self.number(flight)}",
            "ours": f"Got it: {self.flying(flight, listener)} on {self.number(flight)}",
        }[flight.use]
        lines = [f"{opening}{', ' + route if route else ''}, {day_words(flight.day, today)}."]
        lines.append(self.first_time(flight))
        lines += [line for hook in self.after_gate if (line := hook(flight))]  # FL3, FL6
        lines.append(self.watch_line(flight))
        return " ".join(line for line in lines if line)

    def watch_line(self, flight: Flight) -> str:
        """F112b: a flight days away isn't checked until the day before."""
        if self.flights.far(flight):
            return "I'll start checking it the day before."
        return "I'll keep an eye on it."

    def times_found(self, flight: Flight) -> str:
        """F112a: the first times of a flight followed without any."""
        route = self.route(flight.reading)
        lines = [
            f"I have times for {self.number(flight)}{', ' + route if route else ''}, "
            f"{day_words(flight.day, self.flights.today())}.",
            self.first_time(flight),
        ]
        lines += [line for hook in self.after_gate if (line := hook(flight))]
        return " ".join(lines)

    def no_times(self, flight: Flight) -> str:
        why = NO_TIMES.get(self.flights.told(flight, PROBLEM) or "")
        return f"I couldn't check its times yet: {why}." if why else (
            "I couldn't check its times yet."
        )  # fmt: skip

    def leg(self, route: Route) -> str:
        """ "Los Angeles to San Francisco"."""
        ends = [(AIRPORTS[c].town if c in AIRPORTS else "") or c for c in route.leg]
        return f"{ends[0]} to {ends[1]}"

    def which_leg(self, flight: Flight, choices: Sequence[Route], listener: Member | None) -> str:
        who = self.who(flight, listener)
        verb = "are" if who == "you" or len(flight.travellers) > 1 else "is"
        legs = _and([f"{self.leg(r)} at {time_words(r.leaves)}" for r in choices])
        return (
            f"{spaced(flight.number)} is more than one flight a day: {legs}. "
            f"Which one {verb} {who} on, {day_words(flight.day, self.flights.today())}?"
        )

    def whose(self, flight: Flight, listener: Member | None = None) -> str:
        """ "Mom's flight", "your flight", "Mom and Dad's flight"."""
        who = self.who(flight, listener)
        return "Your flight" if who == "you" else f"{who}'s flight"

    def moved(self, flight: Flight, *, later: bool, listener: Member | None = None) -> str:
        """`flight_moved`: the new time, and what it means."""
        reading = flight.reading
        running = "running later" if later else "running early"
        if flight.use == "pickup" and reading is not None:
            gate = gate_time(reading)
            line = (
                f"{self.whose(flight, listener)} is {running}. It's now due at the gate at "
                f"{self.clock(gate)}."
            )
        else:
            line = (
                f"{self.number(flight)} now leaves at "
                f"{self.clock(reading.departure if reading else None)}."
            )
        extra = [x for hook in self.after_move if (x := hook(flight, listener))]
        return " ".join([line, *extra])

    def cancelled(self, flight: Flight, reading: Reading, listener: Member | None = None) -> str:
        lead = flight.lead
        you = lead is not None and listener is not None and lead.member_id == listener.id
        if reading.status == "diverted":
            return (
                f"{self.number(flight)} has been diverted to another airport. I'll keep "
                "following it and say where it lands."
            )
        rebook = (
            "The airline will rebook you"
            if you
            else self.flights.spoken(lead, "The airline will rebook her")
        )
        return (
            f"{self.number(flight)} is cancelled. {rebook}; I'll follow the new flight as "
            "soon as I see it."
        )

    def first_time(self, flight: Flight) -> str:
        reading = flight.reading
        if reading is None:
            return self.no_times(flight)
        if flight.use == "pickup":
            gate = gate_time(reading)
            if gate is None:
                return self.no_times(flight)
            if reading.booked:
                return f"It's due at the gate at {self.clock(gate)}, from the calendar."
            if reading.provisional:
                return (
                    f"It's usually due at the gate at {self.clock(gate)}; I'll have the day's "
                    "own times nearer the day."
                )
            return f"It's due at the gate at {self.clock(gate)}."
        leaves = reading.scheduled_dep
        if leaves is None:
            return self.no_times(flight)
        if reading.booked:
            return f"It leaves at {self.clock(leaves)}, from the calendar."
        if reading.provisional:
            return f"It usually leaves at {self.clock(leaves)}."
        return f"It leaves at {self.clock(leaves)}."

    def buttons(self, flight: Flight) -> list[Button]:
        lead = flight.lead
        if flight.use != "pickup":  # FL6: the bag moves a departure's time too
            return [
                Button("Checked bag", BUTTON, {"flight": flight.id, "do": "bag"}),
                Button("Carry-on only", BUTTON, {"flight": flight.id, "do": "carry_on"}),
                Button("Stop following it", BUTTON, {"flight": flight.id, "do": "off"}),
            ]
        return [
            Button("Checked bag", BUTTON, {"flight": flight.id, "do": "bag"}),
            Button("Carry-on only", BUTTON, {"flight": flight.id, "do": "carry_on"}),
            Button(
                self.flights.spoken(lead, "Someone else is getting her"),
                BUTTON,
                {"flight": flight.id, "do": "someone_else"},
            ),
            Button("Not a pickup", BUTTON, {"flight": flight.id, "do": "not_pickup"}),
        ]


class FlightFollow:
    def __init__(self, services: Services, flights: Flights, words: FlightWords) -> None:
        self.services = services
        self.flights = flights
        self.words = words
        # FL3: a flight's times changed by a button (the bag, the driver): what follows it
        self.on_change: list[Callable[[Flight], Any]] = []
        # FL3 on: other modules' buttons on a flight's messages, by their `do`
        self.buttons_for: dict[str, Callable[[Member, Flight], Awaitable[None]]] = {}
        # FL2: the times were just told (the watcher measures moves from them)
        self.on_told: list[Callable[[Flight], Any]] = []

    def install(self) -> None:
        self.services.tools.register(follow_flight)
        self.services.button_handlers[BUTTON] = self.on_button

    async def tell_watching(self, flight: Flight, *, reply_to: Member | None = None) -> str:
        """`flight_watching` to whoever it's for; the text sent to `reply_to` (or the
        first)."""
        said = ""
        for member in self.flights.audience(flight):
            text = self.words.watching(flight, member)
            await self.services.outbox.send(
                member,
                text,
                priority=Priority.REPLY if reply_to and member.id == reply_to.id
                else Priority.NORMAL,
                kind=WATCHING,
                dedupe_key=f"flight-watching-{flight.id}-{member.id}",
                buttons=self.words.buttons(flight),
            )  # fmt: skip
            if not said or (reply_to is not None and member.id == reply_to.id):
                said = text
        self.flights.tell_once(flight, "watching")
        for hook in self.on_told:
            hook(flight)
        return said

    async def ask_leg(self, flight: Flight, choices: Sequence[Route],
                      reply_to: Member | None = None) -> str:  # fmt: skip
        """F112a: which of the number's flights it is, asked once, a button each."""
        self.flights.tell_once(flight, LEG_ASKED)
        said = ""
        for member in self.flights.audience(flight):
            said = self.words.which_leg(flight, choices, member)
            await self.services.outbox.send(
                member, said,
                priority=Priority.REPLY if reply_to and member.id == reply_to.id
                else Priority.NORMAL,
                kind=WATCHING, dedupe_key=f"flight-leg-{flight.id}-{member.id}",
                buttons=[
                    *(Button(self.words.leg(r), BUTTON,
                             {"flight": flight.id, "do": "leg", "dep": r.dep_iata,
                              "arr": r.arr_iata}) for r in choices),
                    Button("Stop following it", BUTTON, {"flight": flight.id, "do": "off"}),
                ],
            )  # fmt: skip
        return said

    async def tell_found(self, flight: Flight, found: Found, *, reply_to: Member) -> str:
        """A flight just followed: which leg, when nothing says; else that it's watched."""
        if found.choices:
            return await self.ask_leg(flight, found.choices, reply_to)
        return await self.tell_watching(flight, reply_to=reply_to)

    async def _leg_chosen(self, member: Member, flight: Flight, dep: str, arr: str) -> None:
        flight = self.flights.change(flight, dep=dep, arr=arr)
        for key in (ROUTED, LEG_ASKED):  # its legs again, for this one's times
            self.flights.forget(flight, key)
        found = await self.flights.read(flight)
        flight = self.flights.settle(flight, found)
        if found.reading is not None:
            flight = self.flights.keep(flight, found.reading)
        await self.changed(flight)
        await self.tell_watching(flight, reply_to=member)

    async def changed(self, flight: Flight) -> None:
        for hook in self.on_change:
            result = hook(flight)
            if hasattr(result, "__await__"):
                await result

    async def _reply(self, member: Member, text: str, buttons: Sequence[Button] = ()) -> None:
        await self.services.outbox.send(
            member, text, priority=Priority.REPLY, kind=WATCHING, buttons=list(buttons)
        )

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload = event.button.payload
        flight = self.flights.get(int(payload.get("flight") or 0))
        do = str(payload.get("do") or "")
        member = event.member
        if flight is None or (not flight.watching and do != "new"):
            await self._reply(member, "I'm not following that flight any more.")
            return
        if do in self.buttons_for:
            await self.buttons_for[do](member, flight)
            return
        lead = flight.lead
        if do in ("bag", "carry_on"):
            flight = self.flights.change(flight, bag=do == "bag")
            await self.changed(flight)
            said = "a checked bag" if flight.bag else "carry-on only"
            await self._reply(
                member, f"{said[:1].upper()}{said[1:]} it is. {self.words.first_time(flight)}"
                + "".join(f" {line}" for hook in self.words.after_gate
                          if (line := hook(flight))),
                # a message's buttons go with one tap: the others come again
                [b for b in self.words.buttons(flight) if b.payload.get("do") != do],
            )  # fmt: skip
        elif do == "leg":
            await self._leg_chosen(
                member, flight, str(payload.get("dep") or ""), str(payload.get("arr") or "")
            )
        elif do == "someone_else":
            others = [m for m in self.services.store.list_members() if m.id != flight.driver_id]
            if not others:
                await self._reply(member, "There's nobody else in the household to ask.")
                return
            await self._reply(
                member,
                self.flights.spoken(lead, f"Who's getting {self.words.who(flight)}?")
                if lead else "Who's driving?",
                [Button(m.name, BUTTON, {"flight": flight.id, "do": "driver", "m": m.id})
                 for m in others],
            )  # fmt: skip
        elif do == "driver":
            driver_id = int(payload.get("m") or 0)
            driver = next((m for m in self.services.store.list_members() if m.id == driver_id),
                          None)  # fmt: skip
            if driver is None:
                await self._reply(member, "They aren't in the household any more.")
                return
            flight = self.flights.change(flight, driver_id=driver.id)
            await self.changed(flight)
            self.flights.forget(flight, "watching")
            if driver.id != member.id:
                await self.tell_watching(flight)
                await self._reply(member, f"Okay: {driver.name} has it. I've sent the times.")
            else:
                await self._reply(member, f"Okay, it's yours. {self.words.first_time(flight)}")
        elif do == "not_pickup":
            await self._reply(
                member,
                "What is it instead?",
                [
                    Button("A drop-off", BUTTON, {"flight": flight.id, "do": "use_dropoff"}),
                    Button("Stop following it", BUTTON, {"flight": flight.id, "do": "off"}),
                ],
            )
        elif do == "use_dropoff":
            flight = self.flights.change(flight, use="dropoff")
            await self.changed(flight)
            await self._reply(member, f"A drop-off, then. {self.words.first_time(flight)}")
        elif do == "new":  # FL2: after a cancellation
            await self._reply(
                member,
                f"What's the new flight? Something like '{spaced(flight.number)} tomorrow' works.",
            )
        elif do == "off":
            flight = self.flights.change(flight, status="off")
            await self.changed(flight)
            await self._reply(member, f"Okay, I've stopped following {spaced(flight.number)}.")


def _and(parts: Sequence[str]) -> str:
    parts = list(parts)
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + f" and {parts[-1]}"


# ----- the tool --------------------------------------------------------------------------


def _flights(ctx: ToolContext) -> tuple[Flights, FlightFollow]:
    flights = ctx.services.maybe(keys.flights)
    follow = ctx.services.maybe(keys.flight_follow)
    if flights is None or follow is None:
        raise ToolFailed("Flights isn't set up.")
    return flights, follow


def _member_named(ctx: ToolContext, said: str) -> Member | None:
    name = " ".join(said.lower().split())
    if name in ME:
        return ctx.member
    for member in ctx.services.store.list_members():
        if member.name.lower() == name or member.called.lower() == name:
            return member
    return None


def _travellers(
    ctx: ToolContext, flights: Flights, names: Sequence[str], pronouns: str, use: Use
) -> list[Traveller]:
    said = [" ".join(str(n).split()) for n in names if str(n).strip()]
    if not said:
        if use == "ours":
            return [flights.for_member(ctx.member)]
        raise ToolAsks("Not followed: who's flying? Ask.", "Who's on the flight?")
    found: list[Traveller] = []
    for name in said:
        if name.lower() in WE:
            found += [flights.for_member(m) for m in ctx.services.store.list_members()]
            continue
        member = _member_named(ctx, name)
        if member is not None:
            found.append(flights.for_member(member))
        else:
            found.append(flights.guest(name, pronouns if len(said) == 1 else ""))
    return list(dict.fromkeys(found))


FOLLOW_DESCRIPTION = (
    "Follow a flight: someone to pick up when they land ('Mom's on UA 1532 Thursday, can you "
    "get her?'), someone to drop off for their flight, or our own flight ('we fly HA 11 on the "
    "9th'). Themi watches it, works out when to leave, and says when that moves. flight: the "
    "number as said ('UA 1532'). day: their words ('Thursday', 'the 24th', 'tomorrow'), "
    "never worked out by you. who: the names of who's flying ('Mom', 'me', 'Erin'). "
    "pronouns: the traveller's only if they said them, else ''. driver: who picks them up "
    "or drops them off, '' for whoever asked. bag: 'yes' for a checked bag, 'no' for "
    "carry-on only, '' if unsaid."
)


@tool(
    "follow_flight",
    FOLLOW_DESCRIPTION,
    {
        "flight": {"type": "string", "description": "The flight number, as said."},
        "day": {"type": "string", "description": "The day, in their words."},
        "who": {"type": "array", "items": {"type": "string"}},
        "use": {"type": "string", "enum": ["pickup", "dropoff", "ours"]},
        "pronouns": {"type": "string", "enum": ["", "she", "he", "they"]},
        "driver": {"type": "string", "description": "Who drives, or ''."},
        "bag": {"type": "string", "enum": ["", "yes", "no"]},
    },
)
async def follow_flight(ctx: ToolContext, args: dict[str, Any]) -> str:
    flights, follow = _flights(ctx)
    try:
        number = flight_number(str(args.get("flight") or ""))
    except ValueError as exc:
        raise ToolAsks(
            f"Not followed: {exc}. Ask for the number.", "What's the flight number?"
        ) from exc
    said_use = str(args.get("use") or "")
    use: Use = "dropoff" if said_use == "dropoff" else "ours" if said_use == "ours" else "pickup"
    said_day = str(args.get("day") or "")
    today = flights.today()
    try:
        day: date | None = trip_day(said_day, today)
    except ValueError as exc:
        raise ToolFailed(f"Not followed: the day '{said_day}': {exc}.") from exc
    if day is None:
        raise ToolAsks("Not followed: which day? Ask.", f"Which day is {spaced(number)}?")
    travellers = _travellers(
        ctx, flights, list(args.get("who") or []), str(args.get("pronouns") or ""), use
    )
    driver: Member | None = ctx.member
    if use != "ours" and str(args.get("driver") or "").strip():
        driver = _member_named(ctx, str(args["driver"]))
        if driver is None:
            known = _and([m.name for m in ctx.services.store.list_members()])
            raise ToolFailed(f"Nobody here is called '{args['driver']}'. The household: {known}.")
    if (same := flights.same(number, day)) is not None:
        return (
            f"Already following it: {follow.words.watching(same, ctx.member)} "
            "Say that it's already followed."
        )
    found = await flights.look(number, day, use, [ctx.member])
    if not found.known:
        raise ToolFailed(
            f"Not followed: the flight source doesn't know {spaced(number)}. Ask them to "
            "check the number (the airline's code and the flight's)."
        )
    bag = {"yes": True, "no": False}.get(str(args.get("bag") or ""))
    flight = flights.follow(
        ctx.member,
        number,
        day,
        use,
        travellers,
        driver=driver,
        bag=bag,
        operating=found.operating,
        reading=found.reading,
    )
    flight = flights.settle(flight, found)
    await follow.changed(flight)
    text = await follow.tell_found(flight, found, reply_to=ctx.member)
    ctx.answered.append("follow_flight")
    note = "" if found.reading or found.choices else f"\n({NEXT_LOOK})"
    sent_to = flights.audience(flight)
    to = (
        "Sent to them already, word for word"
        if any(m.id == ctx.member.id for m in sent_to)
        else f"Sent to {_and([m.name for m in sent_to])}"
    )
    return f"{to}:\n{text}{note}\nDon't repeat it: a short line at most, or nothing."
