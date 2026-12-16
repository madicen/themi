import asyncio
import contextlib
import random
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime, timedelta

import pytest

from tests.fixtures.db import migrated_db
from themi import clock
from themi.ai.router import Deferred
from themi.scheduler import FAILURE_BACKOFF, MAX_ATTEMPTS, Scheduler
from themi.storage.db import Database


@pytest.fixture
def db() -> Database:
    return migrated_db()


@pytest.fixture
def scheduler(db: Database) -> Scheduler:
    return Scheduler(db, rng=random.Random(7))


def deferred(retry_after: float | None = None) -> Deferred:
    from themi.ai.errors import RetriesExhausted, RetryableError

    errors: list[tuple[str, Exception]] = []
    if retry_after is not None:
        errors.append(
            ("Gemini", RetriesExhausted(1, RetryableError("429", retry_after=retry_after)))
        )
    return Deferred("no AI backend could handle email_triage", errors)


# ----- periodic jobs ----------------------------------------------------------


async def test_periodic_jobs_run_when_due(scheduler: Scheduler, frozen_clock: datetime) -> None:
    runs: list[datetime] = []

    async def flush() -> None:
        runs.append(clock.now())

    scheduler.every("outbox.flush", timedelta(seconds=30), flush)
    assert (await scheduler.run_due()).periodic == ["outbox.flush"]
    assert (await scheduler.run_due()).periodic == []  # not due again yet
    clock.advance(timedelta(seconds=30))
    await scheduler.run_due()
    assert runs == [frozen_clock, frozen_clock + timedelta(seconds=30)]


async def test_a_failing_job_does_not_stop_the_others(
    scheduler: Scheduler, frozen_clock: datetime
) -> None:
    ran: list[str] = []

    async def broken() -> None:
        raise RuntimeError("boom")

    async def fine() -> None:
        ran.append("fine")

    scheduler.every("broken", timedelta(minutes=1), broken)
    scheduler.every("fine", timedelta(minutes=1), fine)
    report = await scheduler.run_due()
    assert report.failures == ["broken"] and ran == ["fine"]
    clock.advance(timedelta(minutes=1))
    assert (await scheduler.run_due()).periodic == ["broken", "fine"]  # still scheduled


async def test_jitter_spreads_runs_within_bounds(
    scheduler: Scheduler, frozen_clock: datetime
) -> None:
    async def noop() -> None:
        return None

    scheduler.every("job", timedelta(minutes=10), noop, jitter=timedelta(minutes=2))
    await scheduler.run_due()
    next_run = scheduler._periodic["job"].next_run
    assert frozen_clock + timedelta(minutes=10) <= next_run <= frozen_clock + timedelta(minutes=12)


def test_duplicate_registrations_are_refused(scheduler: Scheduler) -> None:
    async def noop(*_) -> None:
        return None

    scheduler.every("a", timedelta(minutes=1), noop)
    with pytest.raises(ValueError):
        scheduler.every("a", timedelta(minutes=1), noop)
    scheduler.handler("triage")(noop)
    with pytest.raises(ValueError):
        scheduler.handler("triage")(noop)


# ----- the durable queue ------------------------------------------------------


async def test_queued_jobs_run_once_when_due(scheduler: Scheduler, frozen_clock: datetime) -> None:
    seen: list[dict] = []

    @scheduler.handler("triage")
    async def triage(payload: dict) -> None:
        seen.append(payload)

    scheduler.enqueue("triage", {"message": "m1"})
    later = scheduler.enqueue(
        "triage", {"message": "m2"}, run_after=frozen_clock + timedelta(hours=1)
    )
    await scheduler.run_due()
    await scheduler.run_due()
    assert seen == [{"message": "m1"}]
    clock.advance(timedelta(hours=1))
    await scheduler.run_due()
    assert seen[-1] == {"message": "m2"}
    assert [j["status"] for j in scheduler.jobs()] == ["done", "done"]
    assert later is not None


async def test_deferred_work_is_requeued_and_never_dropped(
    scheduler: Scheduler, frozen_clock: datetime
) -> None:
    calls = 0

    @scheduler.handler("triage")
    async def triage(payload: dict) -> None:
        nonlocal calls
        calls += 1
        if calls <= 20:
            raise deferred()

    scheduler.enqueue("triage", {})
    for _ in range(20):
        await scheduler.run_due()
        clock.advance(timedelta(minutes=5))
    (job,) = scheduler.jobs()
    assert job["status"] == "queued" and job["deferrals"] == 20 and job["attempts"] == 0
    await scheduler.run_due()
    assert scheduler.jobs()[0]["status"] == "done"


async def test_deferral_honours_the_provider_retry_hint(
    scheduler: Scheduler, frozen_clock: datetime
) -> None:
    @scheduler.handler("triage")
    async def triage(payload: dict) -> None:
        raise deferred(retry_after=3600)

    scheduler.enqueue("triage", {})
    await scheduler.run_due()
    (job,) = scheduler.jobs()
    assert datetime.fromisoformat(job["run_after"]) == frozen_clock + timedelta(hours=1)


async def test_other_failures_back_off_then_give_up(
    scheduler: Scheduler, frozen_clock: datetime
) -> None:
    @scheduler.handler("broken")
    async def broken(payload: dict) -> None:
        raise ValueError("bad data")

    scheduler.enqueue("broken", {})
    await scheduler.run_due()
    (job,) = scheduler.jobs()
    assert job["attempts"] == 1 and job["last_error"] == "ValueError"
    assert datetime.fromisoformat(job["run_after"]) == frozen_clock + FAILURE_BACKOFF[0]
    for _ in range(MAX_ATTEMPTS):
        clock.advance(timedelta(hours=3))
        await scheduler.run_due()
    assert scheduler.jobs()[0]["status"] == "failed"
    assert scheduler.jobs()[0]["attempts"] == MAX_ATTEMPTS


async def test_jobs_without_a_handler_wait(scheduler: Scheduler, frozen_clock: datetime) -> None:
    scheduler.enqueue("future_feature", {})
    report = await scheduler.run_due()
    assert report.failures and scheduler.jobs()[0]["status"] == "queued"


def test_dedupe_keys_keep_one_pending_copy(scheduler: Scheduler) -> None:
    assert scheduler.enqueue("triage", {}, dedupe_key="email:abc") is not None
    assert scheduler.enqueue("triage", {}, dedupe_key="email:abc") is None
    assert len(scheduler.jobs()) == 1


def test_jobs_interrupted_by_a_crash_are_requeued(db: Database) -> None:
    scheduler = Scheduler(db)
    job_id = scheduler.enqueue("triage", {})
    db.execute("UPDATE job_queue SET status = 'running' WHERE id = ?", (job_id,))
    restarted = Scheduler(db)
    assert restarted.jobs()[0]["status"] == "queued"


# ----- lanes (AR3) ------------------------------------------------------------


async def until(happened: Callable[[], bool]) -> None:
    for _ in range(400):
        if happened():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("it never happened")


@contextlib.asynccontextmanager
async def running(scheduler: Scheduler) -> AsyncIterator[asyncio.Event]:
    """The scheduler going as Themi runs it, ticking quickly."""
    stop = asyncio.Event()
    task = asyncio.create_task(scheduler.run_forever(stop, tick=timedelta(milliseconds=5)))
    try:
        yield stop
    finally:
        stop.set()
        await asyncio.wait_for(task, 5)


async def test_a_job_that_hangs_holds_up_no_timer_and_no_message(scheduler: Scheduler) -> None:
    done: list[str] = []
    let_go = asyncio.Event()

    async def flush() -> None:
        done.append("flush")

    async def timer(payload: dict[str, object]) -> None:
        done.append("timer")

    async def poll() -> None:
        done.append("poll")
        await let_go.wait()

    async def after() -> None:
        done.append("after")

    scheduler.every("outbox.flush", timedelta(0), flush, prompt=True)
    scheduler.every("gmail.poll", timedelta(minutes=1), poll)
    scheduler.every("vacuum.poll", timedelta(minutes=1), after)
    scheduler.handler("cooking.timer", prompt=True)(timer)
    async with running(scheduler):
        await until(lambda: "poll" in done)
        scheduler.enqueue("cooking.timer")
        await until(lambda: "timer" in done)
        flushes = done.count("flush")
        await until(lambda: done.count("flush") > flushes)
        assert "after" not in done  # the background ones still go in turn
        let_go.set()
        await until(lambda: "after" in done)


async def test_a_job_never_overlaps_itself(scheduler: Scheduler) -> None:
    going = most = runs = 0

    async def slow(payload: dict[str, object] | None = None) -> None:
        nonlocal going, most, runs
        going += 1
        most = max(most, going)
        await asyncio.sleep(0.02)
        going -= 1
        runs += 1

    scheduler.every("outbox.flush", timedelta(0), slow, prompt=True)
    async with running(scheduler):
        await until(lambda: runs >= 3)
    assert most == 1

    going = most = runs = 0
    del scheduler._periodic["outbox.flush"]
    scheduler.handler("cooking.timer", prompt=True)(slow)
    for _ in range(3):
        scheduler.enqueue("cooking.timer")
    async with running(scheduler):
        await until(lambda: runs == 3)
    assert most == 1


async def test_stopping_waits_for_the_job_in_progress(scheduler: Scheduler) -> None:
    done: list[str] = []

    async def slow() -> None:
        done.append("started")
        await asyncio.sleep(0.05)
        done.append("finished")

    scheduler.every("backup", timedelta(minutes=1), slow)
    async with running(scheduler) as stop:
        await until(lambda: done == ["started"])
        stop.set()
    assert done == ["started", "finished"]


async def test_a_job_past_its_limit_is_stopped_and_said(
    db: Database, caplog: pytest.LogCaptureFixture
) -> None:
    short = timedelta(milliseconds=20)
    scheduler = Scheduler(db, periodic_limit=short, queued_limit=short)
    ran: list[str] = []

    async def stuck(payload: dict[str, object] | None = None) -> None:
        await asyncio.Event().wait()

    async def fine() -> None:
        ran.append("fine")

    scheduler.every("gmail.poll", timedelta(minutes=1), stuck)
    scheduler.every("fine", timedelta(minutes=1), fine)
    scheduler.handler("pictures")(stuck)
    job = scheduler.enqueue("pictures")
    report = await scheduler.run_due()
    assert report.failures == ["gmail.poll", f"pictures#{job}"] and ran == ["fine"]
    assert "Job gmail.poll was still going after" in caplog.text
    (row,) = scheduler.jobs()
    assert (row["status"], row["attempts"]) == ("queued", 1)  # tried again later
    assert {t.name: t.stopped for t in scheduler.slowest()} == {
        "gmail.poll": 1, "pictures": 1, "fine": 0,
    }  # fmt: skip


async def test_a_job_giving_up_by_itself_isnt_its_limit(scheduler: Scheduler) -> None:
    async def gives_up() -> None:
        raise TimeoutError("the map service")

    scheduler.every("travel", timedelta(minutes=1), gives_up)
    assert (await scheduler.run_due()).failures == ["travel"]
    assert scheduler.slowest()[0].stopped == 0


async def test_by_hand_everything_due_runs_in_one_go(scheduler: Scheduler) -> None:
    ran: list[str] = []

    def job(name: str) -> Callable[..., Awaitable[None]]:
        async def run(payload: dict[str, object] | None = None) -> None:
            ran.append(name)

        return run

    scheduler.every("poll", timedelta(minutes=1), job("poll"))
    scheduler.every("flush", timedelta(minutes=1), job("flush"), prompt=True)
    scheduler.handler("pictures")(job("pictures"))
    scheduler.handler("timer", prompt=True)(job("timer"))
    scheduler.enqueue("pictures")
    scheduler.enqueue("timer")
    await scheduler.run_due()
    assert ran == ["poll", "flush", "pictures", "timer"]  # the order they always had
