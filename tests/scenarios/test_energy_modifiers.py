"""EM6: the read when a message goes, the residuals the modifiers learn from, the journal's
word for the day, and the weather's conditions. The clock starts on Wednesday 21 October
2026 at 09:00, Pacific time."""

from __future__ import annotations

import json
from datetime import date, timedelta

from tests.fakes.weather import FakeWeather
from tests.scenarios.harness import Scenario
from tests.scenarios.test_journal import PACIFIERS, next_day, talk_about_pacifiers
from themi import clock
from themi.accounts import SYSTEM
from themi.channels.outbox import Priority
from themi.connectors.weather import Day, Forecast
from themi.core import keys
from themi.energy.model import EnergyModel


def energy(scenario: Scenario) -> EnergyModel:
    model = scenario.app.services.energy
    assert isinstance(model, EnergyModel)
    return model


async def test_the_read_goes_with_each_message_and_its_residual_is_learned(
    scenario: Scenario,
) -> None:
    erin = scenario.member("Erin")
    seen: list[float] = []
    energy(scenario).add_condition("always", lambda m, d: True, None)
    await scenario.app.outbox.send(erin, "Bins tonight?", priority=Priority.NORMAL, kind="task")
    row = scenario.app.db.one("SELECT capacity, capacity_band FROM prompt_outcomes")
    assert row is not None and row["capacity"] > 0 and row["capacity_band"] == "steady"
    outcomes = scenario.app.services.outcomes
    assert outcomes is not None
    outcomes.residual_listeners.append(lambda m, at, r: seen.append(r))
    await scenario.advance(hours=9)
    outcomes.expire()
    assert seen == [25 - row["capacity"]]  # ignored: its target, minus what the read was
    learned = scenario.app.db.one("SELECT n, days FROM energy_modifiers WHERE condition = 'always'")
    assert learned is not None and learned["n"] == 1 and learned["days"] == 1


async def test_the_journal_reads_one_word_for_the_day(scenario: Scenario) -> None:
    await talk_about_pacifiers(scenario)
    scenario.primary.queue_structured({**PACIFIERS, "day": "drained"})
    await next_day(scenario)
    [row] = scenario.app.db.query(
        "SELECT value, note FROM energy_signals WHERE source = 'day_read'"
    )
    assert row["value"] == -1.0 and row["note"].startswith("journal:")
    journal = scenario.app.services.get(keys.journal)
    entry_id = int(row["note"].removeprefix("journal:"))
    assert journal.delete(scenario.member("Erin"), entry_id)
    assert scenario.app.db.query("SELECT 1 FROM energy_signals WHERE source = 'day_read'") == []


async def test_the_journal_read_has_its_own_switch(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    assert "journal_read" in scenario.app.store.tracking_inputs()
    scenario.app.store.update_settings(SYSTEM, erin.id, tracking={"journal_read": False})
    await talk_about_pacifiers(scenario)
    scenario.primary.queue_structured({**PACIFIERS, "day": "good"})
    await next_day(scenario)
    assert scenario.app.db.query("SELECT 1 FROM energy_signals WHERE source = 'day_read'") == []


async def test_unclear_or_missing_records_nothing(scenario: Scenario) -> None:
    await talk_about_pacifiers(scenario)
    scenario.primary.queue_structured(PACIFIERS)  # an older model's answer: no "day"
    await next_day(scenario)
    assert scenario.app.db.query("SELECT 1 FROM energy_signals WHERE source = 'day_read'") == []


def keep(scenario: Scenario, *days: Day) -> None:
    forecast = Forecast((), tuple(days))
    scenario.app.db.execute(
        "INSERT INTO weather_forecasts (day, fetched_at, forecast) VALUES (?, ?, ?)",
        (days[-1].day.isoformat(), clock.now().isoformat(), json.dumps(forecast.to_json())),
    )


async def test_the_weathers_conditions(scenario: Scenario, fake_weather: FakeWeather) -> None:
    weather = scenario.app.services.get(keys.weather)
    erin = scenario.member("Erin")
    wed = date(2026, 10, 21)
    keep(scenario, *(Day(wed - timedelta(days=n), 60, 50, code=61) for n in (2, 1, 0)))
    assert weather.gray_stretch(erin, wed)
    assert not weather.gray_stretch(erin, wed - timedelta(days=1))  # only two before it
    assert not weather.hot_day(erin, wed)
    keep(scenario, Day(wed + timedelta(days=1), 95, 70, code=0))
    assert weather.hot_day(erin, wed + timedelta(days=1))
    names = [name for name, _, _ in energy(scenario).modifiers.conditions]
    assert {"gray_stretch", "hot_day", "early_dark", "late_night"} <= set(names)
