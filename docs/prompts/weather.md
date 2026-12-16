# Weather: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| WX1 | Weather: the module, Open-Meteo and the stored forecast | Weather | [x] 2026-11-12 |
| WX2 | Weather: what's noteworthy | Weather | [x] 2026-11-12 |
| WX3 | Weather: NWS alerts in the US | Weather | [x] 2026-11-12 |
| MM5 | Morning message: a weather line when it's noteworthy | Weather | [x] 2026-11-12 |
| WX4 | Weather: NWS forecast when Open-Meteo can't be reached | Weather | [x] 2026-11-13 |

Design source: the [Themi Weather Module Plan](https://claude.ai/artifact/VaszSg2tS76qK2aaLUqtMr).
Read it with the Claude Docs tools, like the other plans. Michael's decisions in the doc
(2026-11-12):

- A freeze is noted only on the first freezing day after one that wasn't.
- A weather line alone is reason enough to send the morning message.
- NWS alerts `auto`: on when home is in the US.
- Units are a module setting (`WEATHER_UNITS`), US units (°F, inches, mph) by default.
- The thresholds (rain 60% and 0.05 in, snow 0.5 in, heat 95°F, cold 10°F, wind 40 mph,
  change 15°F) are defaults, each configurable as a module setting.
- The high goes only on rain and big-change lines.

- Open-Meteo for the forecast (no key, free for personal home automation), NWS
  `api.weather.gov` for official alerts when home is in the US (no key). A generic
  User-Agent, as the travel connector sends Nominatim; no family contact details.
- The location is `family_home` (K4). One forecast and one line for the household.

### WX1 · Weather: the module, Open-Meteo and the stored forecast
Status: [x] 2026-11-12
Depends on: MM4
Read first: the plan's "The weather source", "The module" and "Edge cases and failure";
`themi/connectors/travel.py` (the httpx client pattern); `WebSearchModule` (a connector
module with Test).
- `themi/connectors/weather.py`: an Open-Meteo client behind a `WeatherSource` interface,
  one call (`forecast_days=2`, the family's time zone, the hourly and daily fields the plan
  lists, in °F/in/mph or metric per `WEATHER_UNITS`, default `F`).
- Module settings for the thresholds, with the plan's defaults (`WEATHER_RAIN_CHANCE`,
  `WEATHER_RAIN_IN`, `WEATHER_SNOW_IN`, `WEATHER_HEAT_F`, `WEATHER_COLD_F`,
  `WEATHER_GUST_MPH`, `WEATHER_CHANGE_F`), validated (a chance is 1 to 100, amounts above 0).
- `themi/standard/weather.py`: `WeatherModule` (kind `connector`, off until turned on;
  website line when there's no home address), the `Weather` service on `keys.weather`, the
  hourly `weather.refresh` job, `check()` for Test.
- Its own migration track: `weather_forecasts` (`day`, `fetched_at`, `forecast`, `alerts`).
  Keep yesterday's row, prune older ones. A forecast older than 6 hours isn't used.
- `Weather.ensure_today(timeout=10s)`: a refresh when today's row is missing (used by MM5).
Tests: `tests/fakes/weather.py` (an httpx mock transport with canned answers); parsing,
refresh, pruning, staleness, failure keeping the last good row, no home address.
Golden files: the new module and the `weather.refresh` job.

Notes:
- `themi.connectors.weather.WeatherClient` (a `WeatherSource`): one call with `past_days=1`
  and `forecast_days=2`, always in °F, inches and mph (the rules are in those; °C changes
  only the words). Yesterday's high and low come in the same answer, so the rules don't
  need yesterday's stored row (it's still kept, as the plan says).
- `Hour.at` is when the hour starts, in the family's time zone: Open-Meteo labels an
  hour's sums with its end, so the parser moves them back an hour.
- `themi.standard.weather`: `WeatherSettings` (units, alerts, the seven thresholds,
  validated), `Weather` on `keys.weather` (`refresh`, `latest`, `ensure_today`),
  `WeatherModule` (kind connector, needs "the home address" on /family, its guide
  `setup/weather.md`). Track `weather`, migration 0001: `weather_forecasts`.
- Test asks about a fixed place (Seattle), as travel's does: it runs without the database.
- Not in the family template: turn it on from the Modules page (or `+weather` in
  themi.toml). Needs the home address set on the Family page.
- Tests changed for wiring this prompt added: the golden test's connector list gains
  `fake_weather` (jobs.json gains `weather.refresh`), and `test_modules`' key count is 72.

### WX2 · Weather: what's noteworthy
Status: [x] 2026-11-12
Depends on: WX1
Read first: the plan's "What counts as noteworthy" and "Decisions for Michael".
- `noteworthy(forecast, alerts, yesterday, window) -> str | None`, pure, ranks 2 to 9 of
  the plan's table (rank 1 is WX3's), with thresholds from the module settings. The first
  rule that fires gives the one line. The high goes only on rain and big-change lines.
- `Weather.line(day, window)`: the stored forecast through the rules; None when there's no
  usable forecast.
- Lines are statements, never advice ("Rain likely from about 2 pm", not "take an
  umbrella"). °C mode converts the text only.
Tests: one per rule, a changed threshold setting, the ranking, window edges (rain that ended before the morning time),
"already raining", "most of the day", the first-freeze rule, °C text, a fair day gives None.

Notes:
- `noteworthy(forecast, start, end, settings)`: yesterday comes from the forecast itself
  (WX1's `past_days=1`), so there's no `yesterday` argument. WX3 adds `alerts`.
- `Weather.line(start)`: the waking day from `start` (the morning message's time) to 9 pm
  (`DAY_ENDS`); None with no fresh forecast or after 9 pm.
- Wording: an hour already wet at the start says "this morning" (or afternoon/evening);
  "most of the day" is 75% of the waking hours. Snow rounds to the half inch (whole cm),
  noon is "noon". The first freeze says "this morning" when the day's coldest hour is
  before noon, else "tonight".

### WX3 · Weather: NWS alerts in the US
Status: [x] 2026-11-12
Depends on: WX2
Read first: the plan's rank 1 rule and its edge cases.
- `alerts/active?point=lat,lon` each refresh when alerts are on. `auto`: one `points`
  lookup per home address; a 404 means outside the US, and alerts stay off for it.
- Rank 1: an active Warning, Watch or Advisory overlapping the window (not a Special
  Weather Statement): "Winter Storm Warning from 6 pm." NWS failing alone leaves the
  Open-Meteo rules running.
Tests: on the fake transport: a warning, an advisory outside the window, a statement
skipped, outside the US, NWS down.

Notes:
- `WeatherClient.in_us` and `alerts` (`Accept: application/geo+json`). Kept: `status`
  Actual, not a Cancel, an event ending in Warning, Watch or Advisory; it runs from
  `onset` (else `effective`) to `ends` (else `expires`).
- Migration 0002 on the `weather` track: `weather_home` (the place asked about, and
  whether it's in the US). A failed `points` call is tried again next refresh.
- The line: the gravest alert in force during the waking day (warning, then watch, then
  advisory, then the earliest): "Winter Storm Warning from 6 pm." or, when it's already in
  force, "Heat Advisory in effect today." NWS failing gives no alerts (logged once).
- Tests changed for wiring this prompt moved: WX1's track version (now 2) and the moved
  home test (the last call is now the alerts call).

### MM5 · Morning message: a weather line when it's noteworthy
Status: [x] 2026-11-12
Depends on: WX2 (WX3 adds alerts to the line when it's done)
Read first: the plan's "The line in the morning message"; `MorningMessage.text`,
`_refresh` and `morning`.
- One line under the calendar, above the buttons, only when `Weather.line` gives one;
  through `services.maybe(keys.weather)`, so nothing changes without the module.
- The refresher rebuilds it, so a held message carries the latest forecast.
- The morning job calls `ensure_today` first when today's row is missing.
- A weather line alone is reason enough to send the message (the plan's Decision 2).
Tests: scenarios for a rainy morning, a fair morning (text unchanged), a nothing-on morning
with rain, quiet hours updating the line, the fetch failed, the module off.

Notes:
- `MorningMessage.weather_line(member, day)`: `Weather.line` from their morning time (not
  from when it's sent), so a message held by quiet hours keeps the whole morning in view.
  `_worth_sending` is the one test, for the morning job and the refresher alike.
- The module off is the morning message scenarios as they were (no `fake_weather`); they
  pass unchanged. Scenarios: `tests/scenarios/test_morning_weather.py`.
- Setup for Michael: turn Weather on on the Modules page, with the home address set on
  the Family page. Nothing else: no account, no key.
- Follow-up, not done: the settings page still says "A good-morning message with today's
  calendar, and the rest when I want it"; it could mention the weather.

### WX4 · Weather: NWS forecast when Open-Meteo can't be reached
Status: [x] 2026-11-13
Depends on: WX3, MM5
Read first: the plan's "Edge cases and failure" (the row "Open-Meteo can't be reached, home
in the US", added 2026-11-13) and "Why this pair"; `WeatherClient` (`_get`, `in_us`,
`alerts`), `Weather.refresh` and the `weather_home` row; `WeatherModule.check`.
Why: on 2026-11-13 `api.open-meteo.com` (one IPv4 address, no IPv6) was unreachable from
home (and from a phone) for hours while status sites said it was up; the forecast and the
morning line stopped. The connector's per-phase timeout is now 8 s so Test shows the reason.
- `WeatherClient.nws_forecast(lat, lon, timezone) -> Forecast`: `points/{lat},{lon}` →
  `properties.forecastGridData` → the raw grid. Unpack each ISO 8601 interval series
  (`validTime` "2026-11-13T14:00:00+00:00/PT3H") into hours in the family's time zone:
  `temperature` (°C → °F), `probabilityOfPrecipitation`, `quantitativePrecipitation`
  (mm → in), `snowfallAmount` (mm → in), `windGust` (km/h → mph), `weather` (thunderstorms,
  freezing rain, snow, rain → the nearest WMO code the rules read), and the daily
  `maxTemperature`/`minTemperature`. The same `Forecast` shape as Open-Meteo's, so the rules
  and the line don't change. Reuse the `points` answer the US check already makes where it
  can (the grid URL can be kept on `weather_home`).
- The grid has no yesterday: `Weather.refresh` fills yesterday's high and low from the
  stored yesterday row; with no row, the rules that need yesterday don't fire.
- The fallback, in `Weather.refresh`: when Open-Meteo raises `WeatherError` and home is in
  the US (the `weather_home` row), fetch from NWS. NWS stays the source for 3 hours after an
  Open-Meteo failure (kept with the forecast row, times from `themi.clock`), then Open-Meteo
  is tried again. Outside the US, or NWS failing too: as before (the last good forecast
  within 6 hours, else no line). Log once per outage which source is in use. The stored row
  records its source.
- `WeatherModule.check` (Test, Seattle): Open-Meteo first; when it fails, NWS, and the
  answer says both: "Open-Meteo didn't answer (couldn't reach the weather service
  (ConnectTimeout)); the National Weather Service did, so forecasts carry on in the US."
  Keep the whole check inside the portal's 20 s Test wait (`TEST_WITHIN`).
- Nothing the family reads changes: the line's wording is the same from either source.
Tests: `tests/fakes/weather.py` gains canned `points` and gridpoint answers (a rainy
afternoon, snow, a 3-hour interval, a thunderstorm); parsing and unit conversion; interval
unpacking across midnight and a DST change; the fallback on an Open-Meteo 503 and on a
timeout; the 3-hour stickiness (advance the clock); outside the US no NWS call; NWS failing
too keeps the last good row; yesterday from the stored row; Test's two messages.
Scenario: a rainy morning line while Open-Meteo is down (`tests/scenarios/test_morning_weather.py`).
Golden files: none expected to change.

Notes:
- `WeatherClient.nws_grid` (the `points` answer's `forecastGridData`; None on a 404) and
  `nws_forecast(grid_url, tz)`; `in_us` is now `nws_grid(...) is not None`. Only grid
  addresses on NWS's own host are fetched. Units follow each series' `uom`. Highs go to the
  day their period starts, lows to the morning their night ends. A weather word with
  coverage slight chance, chance, isolated or scattered doesn't set the code; sky cover does
  (0 to 3).
- Kept on `weather_home` (migration 0003), not the forecast row: `grid_url` (asked with the
  US check, so no extra `points` call) and `nws_until`. `weather_forecasts.source` says which
  service a row came from. A home asked about before WX4 gets its grid on first need.
- Whichever service goes first, the other is tried when it fails: NWS failing during its
  3 hours brings Open-Meteo back early. Days missing from NWS (yesterday, and today's high
  late in the day) come from the kept rows, newest first.
- Test gives Open-Meteo 10 s (`TEST_OPEN_METEO_WITHIN`), leaving NWS the rest of the
  portal's 20 s. Its answer when NWS stands in starts "Open-Meteo didn't answer (...)", shown
  by the portal as "Weather didn't work: ...".
- Tests changed for behaviour this prompt changed: the track version is 3; the Test 503
  test, the failed-refresh test and MM5's "can't be had" scenario now fail NWS's grid too,
  so they still cover both services down (with Open-Meteo alone failing, NWS now answers).
- Fake: `FakeWeather` serves NWS's grid from the same hours and days (`hang(kind)` for a
  timeout, `grid` for a raw grid). Tests: `tests/unit/test_weather_nws.py`; scenario
  `test_with_open_meteo_down_the_line_comes_from_nws`.
- Setup: none. Rebuild and redeploy the Pi to get it.
