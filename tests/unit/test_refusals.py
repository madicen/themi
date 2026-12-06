from themi.core.refusals import Refusal, open_refusals, subject_of, with_not_done

STOP = "\"Costco\" isn't a kind of stop on the way (gas is). If they're doing something there…"


def test_a_refusal_put_right_later_is_dealt_with() -> None:
    calls = [("add_calendar_event", "failed", STOP), ("add_calendar_event", "ok", "On.")]
    args = [{"title": "Drop Allie at Lincoln"}, {"title": "Drop Allie at Lincoln", "stop": ""}]
    assert open_refusals(calls, args) == []


def test_a_refusal_beside_another_call_that_went_through_is_open() -> None:
    """By call, not by tool name: the dentist went on, the drop-off didn't."""
    calls = [("add_calendar_event", "ok", "On."), ("add_calendar_event", "failed", STOP),
             ("add_calendar_event", "ok", "On.")]  # fmt: skip
    args = [{"title": "Dentist"}, {"title": "Drop Allie at Lincoln"}, {"title": "Costco"}]
    (open_,) = open_refusals(calls, args)
    assert open_ == Refusal(
        "add_calendar_event", "Drop Allie at Lincoln", "\"Costco\" isn't a kind of stop on the "
        "way (gas is)."
    )  # fmt: skip


def test_put_right_by_another_tool_naming_it() -> None:
    """F80g: the add refused as a correction, then change_list_item renamed it."""
    calls = [("add_to_things_to_buy", "failed", "That changes Meow Meow food."),
             ("change_list_item", "ok", "Renamed.")]  # fmt: skip
    args = [{"items": [{"name": "Mimi food"}]},
            {"list": "Things to Buy", "item": "Meow Meow food", "rename": "Mimi food"}]  # fmt: skip
    assert open_refusals(calls, args) == []


def test_subjects() -> None:
    assert subject_of({"title": " Pick  up ativan "}) == "Pick up ativan"
    assert subject_of({"items": [{"name": "milk"}, {"name": "eggs"}]}) == "milk, eggs"
    assert subject_of({"items": ["milk"]}) == "milk"
    assert subject_of({"task_id": 3}) == ""
    assert open_refusals([("x", "failed", "No.")], [{"task_id": 3}]) == []  # nothing to name


def test_the_not_done_line() -> None:
    plain = Refusal("t", "Drop Allie at Lincoln", "Lincoln isn't on the map.")
    for_model = Refusal("t", "Pick up ativan", 'Send before = "Allie".')
    reply = with_not_done("On your calendar: Dentist.", [plain, for_model])
    assert reply.splitlines()[1:] == [
        "Not done: Drop Allie at Lincoln: Lincoln isn't on the map.",
        "Not done: Pick up ativan.",
    ]
    said = "I couldn't add the drop-off for Allie at Lincoln."
    assert with_not_done(said, [plain]) == said  # said already, in its own words


def test_put_right_by_the_tool_the_refusal_pointed_to() -> None:
    """A rule refused with "use set_sender_levels", then set_sender_levels went through."""
    calls = [("propose_rule", "failed", "Not a rule: use set_sender_levels for a sender."),
             ("set_sender_levels", "ok", "Set.")]  # fmt: skip
    args = [{"text": "No alerts for the Stanford message"}, {"sender": "Joyous Care"}]
    assert open_refusals(calls, args) == []
