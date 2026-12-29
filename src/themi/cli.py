"""Command-line entry point. Subcommands are added by later prompts."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from themi import __version__
from themi.storage.secrets import generate_key

if TYPE_CHECKING:
    from themi.accounts import AccountStore
    from themi.backup import Backups, RestoreReport
    from themi.config import InstanceConfig
    from themi.runtime import Runtime
    from themi.settings import Settings
    from themi.storage.db import Database

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="themi", description="Themi household assistant")
    parser.add_argument("--version", action="version", version=f"themi {__version__}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser(
        "keygen", help="print a new secret key for THEMI_SECRET_KEY (keep it safe and backed up)"
    )
    commands.add_parser("init", help="first-run setup: create the family and its first admin")
    invite = commands.add_parser(
        "invite", help="add a member (or re-issue a code) and print their Telegram invite code"
    )
    invite.add_argument("name")
    invite.add_argument("--admin", action="store_true", help="make the new member an admin")
    child = commands.add_parser(
        "child", help="add a child to the household (KM1: no login, kept for the grown-ups)"
    )
    child.add_argument("name")
    child.add_argument("--born", required=True, help="birth date, YYYY-MM-DD")
    child.add_argument("--called", default="", help="what the family calls them")
    child.add_argument("--pronouns", choices=("she", "he", "they"), default="they")
    child.add_argument(
        "--guardian", action="append", default=[], help="who acts for them; once for each"
    )
    commands.add_parser("run", help="run Themi: Telegram bot, scheduler and website")
    config = commands.add_parser("config", help="what this Themi is made of (themi.toml)")
    config_commands = config.add_subparsers(dest="config_command", required=True)
    config_commands.add_parser(
        "show", help="the template, the modules that will load, and their settings sections"
    )
    login = commands.add_parser(
        "login-link", help="print a one-time website sign-in link for a member (10 minutes)"
    )
    login.add_argument("name")
    picture = commands.add_parser(
        "picture", help="draw one of Themi's pictures to a file, to look at it (DC3)"
    )
    picture.add_argument(
        "kind", choices=("day_card", "tasks", "routines"), help="which picture (F42g: lists)"
    )
    picture.add_argument("--member", required=True, help="whose, by name")
    picture.add_argument("--day", default="", help="YYYY-MM-DD (default: their today)")
    picture.add_argument("--out", required=True, help="a .png or .svg file to write")
    picture.add_argument("--who", default="me", help="tasks: me, everyone or a name (F43b)")
    picture.add_argument(
        "--with-chores", action="store_true", help="tasks: their chart's chores first (F43b)"
    )
    feedback = commands.add_parser(
        "feedback", help="print new /bug and /idea reports from the chat, to paste into Claude"
    )
    feedback.add_argument("--all", action="store_true", help="include reviewed reports")
    feedback.add_argument(
        "--done", type=int, nargs="+", metavar="ID", help="mark these reports reviewed"
    )
    feedback.add_argument(
        "--wrong-tool",
        nargs=2,
        metavar=("REPLY", "TOOL"),
        help="label a reply marked 👎: the tool it should have used, or none",
    )
    feedback.add_argument(
        "--not-wrong", type=int, metavar="REPLY", help="clear a 👎 mark: the reply was right"
    )
    feedback.add_argument(
        "--pictures",
        metavar="FOLDER",
        help="write the listed reports' screenshots to this folder (decrypted)",
    )
    energy = commands.add_parser("energy", help="the energy model (EM2b)")
    energy_commands = energy.add_subparsers(dest="energy_command", required=True)
    relearn = energy_commands.add_parser(
        "relearn", help="re-learn the hour-of-week baselines through the kinds table"
    )
    relearn.add_argument("--force", action="store_true", help="run again, though it has run")
    check = energy_commands.add_parser(
        "check", help="how often the read matched what people showed (EM7; bands only)"
    )
    check.add_argument("--days", type=int, default=30)
    backup = commands.add_parser(
        "backup", help="take an encrypted backup now (or --list the ones in storage)"
    )
    backup.add_argument("--list", action="store_true", help="list snapshots instead")
    backup.add_argument(
        "--use-folder", action="store_true",
        help="start using the folder in THEMI_BACKUP_DIR (once, with its drive plugged in)",
    )  # fmt: skip
    restore = commands.add_parser(
        "restore", help="restore the database from a snapshot (stop Themi first)"
    )
    restore.add_argument("snapshot", help="a snapshot name from `themi backup --list`, or latest")
    restore.add_argument(
        "--dry-run", action="store_true", help="fetch, decrypt and check it, but change nothing"
    )
    restore.add_argument("--yes", action="store_true", help="really replace the database")
    cozyla = commands.add_parser("cozyla", help="the Cozyla wall calendar (unofficial API)")
    cozyla_commands = cozyla.add_subparsers(dest="cozyla_command", required=True)
    cozyla_check = cozyla_commands.add_parser(
        "check", help="sign in and show the lists and members, changing nothing"
    )
    cozyla_check.add_argument(
        "--titles", action="store_true", help="also list the open to-dos on COZYLA_TODO_LIST"
    )
    cozyla_check.add_argument(
        "--fields",
        action="store_true",
        help="also print every field of each open to-do on COZYLA_TODO_LIST, in Cozyla's order",
    )
    keep = commands.add_parser(
        "keep", help="Google Keep, for groceries said to Google Home (unofficial API)"
    )
    keep_commands = keep.add_subparsers(dest="keep_command", required=True)
    keep_link = keep_commands.add_parser(
        "link", help="link a member's Google Keep: its shopping list goes on the grocery list"
    )
    keep_link.add_argument("name")
    keep_link.add_argument("--list", default="Shopping list", help="the Keep list to watch")
    keep_unlink = keep_commands.add_parser("unlink", help="forget a member's Google Keep")
    keep_unlink.add_argument("name")
    tuya = commands.add_parser("tuya", help="the SmartLife feeders, through Tuya's cloud")
    tuya_commands = tuya.add_subparsers(dest="tuya_command", required=True)
    tuya_capture = tuya_commands.add_parser(
        "capture",
        help="read each linked Tuya device's data points and save them as test fixtures "
        "(no ids, keys or names), so a mapping can be written for its model",
    )
    tuya_capture.add_argument("--out", default="tuya-captures", help="the folder to write to")
    email = commands.add_parser("email", help="email notices")
    email_commands = email.add_subparsers(dest="email_command", required=True)
    try_link = email_commands.add_parser(
        "try-link",
        help="F58a: print the page that tries each Gmail app link, for one email notice",
    )
    try_link.add_argument("email_id", nargs="?", type=int, help="the email (default: newest)")
    try_link.add_argument(
        "--member", type=int, default=None, help="the newest email notice this member got"
    )
    catgenie = commands.add_parser("catgenie", help="the litter box, through CatGenie's cloud")
    catgenie_commands = catgenie.add_subparsers(dest="catgenie_command", required=True)
    catgenie_capture = catgenie_commands.add_parser(
        "capture",
        help="read what the litter box reports, and the app's notifications, and save them as "
        "a test fixture (no ids, names or numbers), so its errors can be put in words",
    )
    catgenie_capture.add_argument(
        "--out", default="catgenie-captures", help="the folder to write to"
    )
    return parser


def _add_child(
    name: str, born: str, called: str, pronouns: str, guardians: Sequence[str] = ()
) -> str:
    """KM1: `themi child Alex --born 2026-08-14 --called Allie --pronouns she`."""
    from datetime import date

    from themi.accounts import SYSTEM, InvalidValue

    try:
        birth_date = date.fromisoformat(born)
    except ValueError as exc:
        raise InvalidValue(f"--born needs a date like 2026-08-14, not {born!r}") from exc
    store = _store()
    here = {m.name.lower(): m.id for m in store.list_members()}
    if unknown := [g for g in guardians if g.lower() not in here]:
        raise InvalidValue(f"nobody here is called {unknown[0]}")
    child = store.create_child(
        SYSTEM,
        name,
        birth_date,
        nickname=called,
        pronouns=pronouns,
        guardians=[here[g.lower()] for g in guardians] or None,
    )
    return f"{child.called} is part of the household now."


def _store() -> AccountStore:
    # Imported here so `themi keygen` works before any settings exist.
    from themi.accounts import AccountStore
    from themi.settings import Settings
    from themi.storage import open_database

    settings = Settings.load()
    return AccountStore(open_database(settings.db_path), settings.cipher())


def build_runtime(
    settings: Settings,
    *,
    connectors: Mapping[str, Sequence[object]] | None = None,
    config: InstanceConfig | None = None,
    **runtime_options: Any,
) -> Runtime:
    """Wire Themi from its settings, as `themi run` (and `make dev`) runs it.

    The modules come from themi.toml, or the family template (CR5a). `connectors` instead
    puts the family's modules on these clients, by module (`make dev` passes the fakes, D5a)."""
    from themi.app import build_app
    from themi.channels.telegram import TelegramChannel
    from themi.runtime import Runtime
    from themi.settings import SettingsError
    from themi.storage import open_database
    from themi.storage.secrets import Secret

    template = None
    report = None
    from themi.config import load_template, on_clients, resolve_start, with_roles
    from themi.modules.store import ModuleSecrets

    # SP1: a module's problem leaves it off and Themi starts; Telegram with no token is
    # one of those, said on the dashboard rather than stopping everything.
    unavailable = {}
    if settings.telegram_enabled and settings.telegram_bot_token is None:
        unavailable["telegram"] = "it needs a bot token (TELEGRAM_BOT_TOKEN, from @BotFather)"
    db = open_database(settings.db_path)
    stored = ModuleSecrets(db, settings.cipher()).all()  # SP2: set on the Modules page
    if connectors is not None and config is None:  # `make dev`: the family, on the fakes
        modules = on_clients(connectors)
    elif connectors is not None and config is not None:  # CR16: any setup, on the fakes
        config = _chat_in_the_simulator(config)
        on_fakes = {m.name: m for m in on_clients(connectors)}
        modules, report = resolve_start(config, settings, given=on_fakes, unavailable=unavailable)
        template = with_roles(load_template(config.template), config)  # MP5
    else:  # CR5a: the modules themi.toml (or the family template) names
        config = config or _instance_config(settings, db)
        modules, report = resolve_start(config, settings, unavailable=unavailable, stored=stored)
        template = with_roles(load_template(config.template), config)  # MP5
    if config is not None and not settings.public_url and config.core.get("public_url"):
        # SP2: the website's address, as set on the Modules page (the environment wins)
        settings = settings.model_copy(
            update={"public_url": str(config.core["public_url"]).rstrip("/")}
        )
    for line in report.warnings() if report is not None else ():
        log.warning("%s", line)
    # CR20b: Telegram's channel, when the setup has the telegram module (the family's
    # always does). The runner builds it, since only it knows the simulator's address.
    telegram = any(m.name == "telegram" for m in modules)
    if telegram and settings.telegram_enabled and settings.telegram_bot_token is None:
        raise SettingsError("TELEGRAM_BOT_TOKEN is required to run Themi (get one from @BotFather)")
    # With Telegram disabled the channel is never started; sends simply queue.
    token = settings.telegram_bot_token or Secret("0:telegram-disabled")
    api = settings.telegram_api_url  # set only for the simulator
    app = build_app(
        db,
        settings.cipher(),
        (
            lambda store: TelegramChannel.from_token(
                token,
                store,
                None,
                base_url=f"{api}/bot" if api else None,
                base_file_url=f"{api}/file/bot" if api else None,
            )
        )
        if telegram
        else None,
        backup=settings.backup,
        tool_routing=settings.tool_routing,
        conversation_mode=settings.conversation_mode,
        control_dir=settings.control_dir,
        modules=modules,
        template=template,
        report=report,
    )
    from themi.accounts.claim import CODE_FILE, Claim
    from themi.web import site_base_url

    claim = Claim(app.store)
    if claim.needed():  # SP7a: a new Themi, claimed on its website
        code = claim.make(settings.db_path.parent)
        log.warning(
            "Nobody has set up this Themi yet. Open its website (%s) and enter the claim "
            "code %s (it's also in %s).",
            site_base_url(settings.public_url, settings.http_host, settings.http_port),
            code,
            settings.db_path.parent / CODE_FILE,
        )
    app.services.instance_config = config  # SP4: for the Modules page
    app.services.environment = dict(settings.environment)
    app.services.settings = settings
    return Runtime(
        app,
        host=settings.http_host,
        port=settings.http_port,
        telegram_enabled=settings.telegram_enabled,
        public_url=settings.public_url,
        **runtime_options,
    )


def config_report(settings: Settings, env: dict[str, str] | None = None) -> str:
    """`themi config show`: where the config came from, the template, and each module."""
    from themi.config import config_path, load_config, load_template, resolve_start
    from themi.modules.settings import plain_values, read_settings

    path = config_path(env)
    config = load_config(path)
    modules, report = resolve_start(config, settings)  # SP1: what starts, and what doesn't
    template = load_template(config.template)
    lines = [
        f"Config: {path if path else 'none (the family template, from the environment)'}",
        f"Template: {template.name}",
        *(["Private: on (nothing leaves the home)"] if config.private else []),
        f"Modules ({len(modules)}):",
        *(f"  {m.name}" for m in modules),
    ]
    left_out = report.lines()
    if left_out:
        lines.append("Left out:")
        lines += left_out
    warnings = report.warnings()
    if warnings:
        lines.append("To look at:")
        lines += [f"  {w}" for w in warnings]
    for module in modules:  # CR5b: each module's settings, secrets left out
        model = type(module).settings
        if model is None:
            continue
        values = plain_values(
            read_settings(
                model, settings.environment, config.sections.get(module.name, {}), module.name
            )
        )
        lines.append(f"[module.{module.name}]")
        lines += [f"  {key} = {value!r}" for key, value in values.items()]
    return "\n".join(lines)


def _run() -> None:
    from themi.logs import configure_logging
    from themi.settings import Settings, ensure_secret_key, read_dotenv

    made = ensure_secret_key({**read_dotenv(Path(".env")), **os.environ})  # SP2
    settings = Settings.load()
    configure_logging(settings.log_level)
    if made is not None:
        log.warning("Made a new secret key at %s. Save a copy somewhere safe.", made)
    runtime = build_runtime(settings)

    async def main() -> None:
        runtime.install_signal_handlers()
        await runtime.run()

    from themi.runtime import PortInUse, reexec, run_to_end

    try:
        stuck = run_to_end(main())
    except PortInUse as exc:
        log.error("%s", exc)
        raise SystemExit(1) from None
    if runtime.restart_requested:  # SP6: asked for on the Modules page
        log.info("Starting again, with the Modules page's changes")
        reexec()  # replaces the process, stuck tasks and threads with it
    if stuck:  # their threads could hold up the interpreter's exit too
        logging.shutdown()
        os._exit(0)


def _picture(
    kind: str, name: str, day: str, out: str, who: str = "me", with_chores: bool = False
) -> int:
    """`themi picture day_card --member Erin --out card.png`: a picture as it would be
    sent, drawn from this Themi's own data, written to a file."""
    import asyncio
    from datetime import date

    from themi.core import keys
    from themi.settings import Settings

    runtime = build_runtime(Settings.load())
    app = runtime.app
    drawings = app.services.maybe(keys.drawings)
    if drawings is None:
        print("Drawings is off: turn it on on the Modules page.", file=sys.stderr)
        return 1
    member = app.store.member_by_name(name)
    if member is None:
        print(f"There's no member called {name}.", file=sys.stderr)
        return 1
    card = drawings.day_card
    when = date.fromisoformat(day) if day else card.today(member)
    path = Path(out)
    if kind in ("tasks", "routines"):  # F42g
        from themi.standard import list_card, task_card

        if kind == "tasks":  # F43b: cards
            cards = task_card.task_cards(app.services, member, who, with_chores)
            data, svg = cards, task_card.cards_svg(cards) if cards else ""
        else:
            routines = list_card.routines_data(app.services, member, when)
            data, svg = routines, list_card.list_svg(routines) if routines else ""
        if data is None:
            print(f"{member.name} has nothing on their {kind} to draw.", file=sys.stderr)
            return 1
        if path.suffix == ".svg":
            path.write_text(svg)
        else:
            drawn = asyncio.run(drawings.png(svg, list_card.PNG_WIDTH))
            if drawn is None:
                print("The picture couldn't be drawn; the log says why.", file=sys.stderr)
                return 1
            path.write_bytes(drawn)
        print(f"Wrote {path} ({kind}, {member.name}, {data.day:%a %d %b})")
        return 0
    if path.suffix == ".svg":
        path.write_text(card.svg(member, when))
    else:
        png = asyncio.run(card.png(member, when))
        if png is None:
            print("The picture couldn't be drawn; the log says why.", file=sys.stderr)
            return 1
        path.write_bytes(png)
    print(f"Wrote {path} ({kind}, {member.name}, {when:%a %d %b})")
    return 0


def _login_link(name: str) -> str:
    from themi.accounts import AccountsError
    from themi.settings import Settings
    from themi.web import site_base_url
    from themi.web.auth import WebAuth

    store = _store()
    member = store.member_by_name(name)
    if member is None:
        raise AccountsError(f"there's no member called {name}")
    settings = Settings.load()
    base = site_base_url(settings.public_url, settings.http_host, settings.http_port)
    return f"{base}/login/{WebAuth(store).create_link_token(member)}"


def _keep_home() -> bool:
    """TP3: with Private on, nothing this command does goes outside the home."""
    from themi.config import config_path, load_config
    from themi.outside import guard
    from themi.settings import SettingsError, read_dotenv

    try:
        private = load_config(config_path({**read_dotenv(Path(".env")), **os.environ})).private
    except SettingsError:
        return False  # the command says what's wrong with the file, and goes no further
    if private:
        guard.start()
    return private


def _backups() -> tuple[Settings, list[Backups]]:
    from themi.backup import places
    from themi.settings import Settings, SettingsError

    settings = Settings.load()
    if settings.backup is None:
        raise SettingsError(
            "backups aren't set up: THEMI_BACKUP_ENDPOINT, _BUCKET, _ACCESS_KEY_ID and "
            "_SECRET_ACCESS_KEY, or THEMI_BACKUP_DIR for a folder (see docs/DEPLOY.md)"
        )
    return settings, places(settings.backup, settings.cipher())


def _use_folder() -> None:
    """TP10: mark the folder, so an empty one where a drive should be is never written to."""
    from themi.backup import FolderClient
    from themi.settings import Settings, SettingsError

    settings = Settings.load()
    if settings.backup is None or settings.backup.folder is None:
        raise SettingsError("set THEMI_BACKUP_DIR to the folder first (see docs/DEPLOY.md)")
    client = FolderClient(settings.backup.folder)
    client.use()
    print(f"Themi will keep backups in {client.folder}.")
    if client.same_disk_as(Path(settings.db_path)):
        print(
            "This folder is on the same disk as Themi's database, so they'd be lost together. "
            "If it should be a drive, the drive isn't mounted there: mount it, then run this "
            "again."
        )


def _backup(list_only: bool) -> None:
    import asyncio

    from themi.backup import FolderError, S3Error
    from themi.storage import open_database

    settings, backups = _backups()
    if list_only:
        reached = 0
        for place in backups:
            where = f" in {place.config.folder}" if place.place == "folder" else ""
            try:
                snapshots = asyncio.run(place.snapshots())
            except (FolderError, S3Error) as exc:
                if len(backups) == 1:
                    raise
                print(f"Not listed: {exc}")
                continue
            reached += 1
            for s in snapshots:
                print(f"{s.key}  {s.taken_at.isoformat()}  {s.size:,} bytes")
            keep = place.config.keep_days
            print(f"{len(snapshots)} snapshot(s){where}; kept for {keep} days.")
        if not reached:
            raise SystemExit("Neither place could be reached.")
        return
    from themi.accounts import AccountStore
    from themi.backup.job import BackupJob
    from themi.outside import Home

    store = AccountStore(open_database(settings.db_path), settings.cipher())
    home = Home() if _keep_home() else None

    async def each() -> list[str]:
        results = []
        for place in backups:
            # A by-hand run reports here, not in Telegram.
            job = BackupJob(store, place, None, home=home)
            if await job.may_go():
                results.append(await job.backup_now())
            elif len(backups) == 1:
                raise SystemExit("Private is on, and backups are set to go outside your home.")
            else:
                print("Private is on, so no backup went to the storage outside your home.")
        return results

    results = asyncio.run(each())
    for result in results:
        print(f"Backup {result}.")
    if "failed" in results:
        raise SystemExit("The backup failed; the log above says why.")


async def _place_of(backups: list[Backups], name: str) -> Backups:
    """TP10: the place that has the snapshot: for `latest`, the one with the newest."""
    from themi.backup import BackupError, FolderError, S3Error

    if len(backups) == 1:
        return backups[0]
    found = []
    problems = []
    for place in backups:
        try:
            found.append((await place.find(name), place))
        except (BackupError, FolderError, S3Error) as exc:
            problems.append(str(exc))
    if not found:
        raise BackupError("; ".join(problems))
    for problem in problems:  # `latest` may be newer in the place that can't be reached
        print(f"Only looked in one place: {problem}")
    return max(found, key=lambda pair: pair[0].taken_at)[1]


def _restore(name: str, dry_run: bool, yes: bool) -> None:
    import asyncio
    from pathlib import Path

    settings, backups = _backups()
    if not dry_run and not yes:
        raise SystemExit(
            "Restoring replaces the database (the current one is kept beside it). Stop Themi "
            "first, then run again with --yes, or use --dry-run to only check the snapshot."
        )

    async def fetch() -> RestoreReport:
        place = await _place_of(backups, name)
        return await place.restore(name, Path(settings.db_path), dry_run=dry_run)

    report = asyncio.run(fetch())
    counts = ", ".join(f"{n} {t}" for t, n in report.counts.items())
    print(f"Snapshot {report.snapshot.key} from {report.snapshot.taken_at.isoformat()}")
    print(f"  integrity: {report.integrity}; schema {report.schema_version}; {counts}")
    if dry_run:
        print("Dry run: nothing was changed.")
        return
    print(f"Restored to {report.restored_to}.")
    if report.previous_moved_to:
        print(f"The previous database is kept at {report.previous_moved_to}.")
    print("Start Themi again; any newer migrations run on startup.")


def _site() -> str:
    """The website's address, for a link to join there."""
    from themi.settings import Settings
    from themi.web import site_base_url

    settings = Settings.load()
    return site_base_url(settings.public_url, settings.http_host, settings.http_port)


def _bot_username() -> str | None:
    """The bot's username (Telegram's getMe), for tap-to-start invite links.
    None without a token, or if Telegram can't be reached: the code still works."""
    import httpx

    from themi.settings import Settings

    settings = Settings.load()
    if settings.telegram_bot_token is None:
        return None
    base = settings.telegram_api_url or "https://api.telegram.org"
    try:
        response = httpx.get(f"{base}/bot{settings.telegram_bot_token.reveal()}/getMe", timeout=5)
        return str(response.json()["result"]["username"])
    except Exception:  # never show the request: its URL holds the token
        return None


def _energy_relearn(force: bool) -> int:
    """`themi energy relearn`: EM2b's one-off replay (the energy job also runs it once)."""
    from themi.config import available_modules
    from themi.energy.kinds import KindTable
    from themi.energy.relearn import relearn

    kinds = KindTable()
    for module in available_modules().values():
        for kind in module.message_kinds:
            kinds.declare(kind.name, kind.energy)
    replayed = relearn(_store().db, kinds, force=force)
    if replayed is None:
        print("Already re-learned; --force runs it again.")
    else:
        print(f"Re-learned the baselines from {replayed} outcomes.")
    return 0


def _energy_check(days: int) -> int:
    """`themi energy check`: EM7's calibration report, for the command line only."""
    from themi.energy.calibration import check_text
    from themi.energy.model import EnergyModel

    model = EnergyModel(_store())
    print(check_text(model.calibration.check(days), days))
    return 0


def _feedback(
    include_reviewed: bool,
    done: list[int] | None,
    wrong_tool: list[str] | None = None,
    not_wrong: int | None = None,
    pictures: str | None = None,
) -> int:
    from pathlib import Path

    from themi.core.naming import NamingRefusals
    from themi.core.naming import report as naming_report
    from themi.standard.feedback import FeedbackBook, picture_name
    from themi.standard.wrong_replies import (
        LABEL_WORDS,
        ReplyReview,
        ReviewError,
        report,
        stub_text,
    )

    store = _store()
    book = FeedbackBook(store.db, store.cipher)
    review = ReplyReview(store.db)
    if done:
        marked = book.mark_reviewed(done)
        print(f"Marked {marked} of {len(done)} as reviewed.")
        return 0
    if wrong_tool or not_wrong is not None:
        reply_text, tool = wrong_tool if wrong_tool else (str(not_wrong), None)
        if not reply_text.isdigit():
            print("The reply is a number, as `themi feedback` lists it.", file=sys.stderr)
            return 1
        try:
            reply, stub = review.label(int(reply_text), tool)
        except ReviewError as exc:
            print(exc, file=sys.stderr)
            return 1
        assert reply.label is not None
        print(f"Reply {reply.id}: {LABEL_WORDS[reply.label]}.")
        if stub is not None:
            print("A case for tests/evals/cases.json:")
            print(stub_text(stub))
        return 0
    family = store.get_family()
    items = book.items(include_reviewed)
    if pictures:  # F34o: the screenshots, decrypted, only where they asked
        folder = Path(pictures).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        written = 0
        for item in items:
            for n, kept in enumerate(book.pictures([item.id]), 1):
                (folder / picture_name(item.id, kept, n)).write_bytes(kept.data)
                written += 1
        print(f"Wrote {written} screenshot(s) to {folder}.", file=sys.stderr)
    print(book.report(items), end="")
    marked_report = report(review.unlabelled(), family.timezone if family else "UTC")
    if marked_report:
        print("\n" + marked_report, end="")
    refusals = naming_report(NamingRefusals(store.db).weeks(), family.timezone if family else "UTC")
    if refusals:
        print("\n" + refusals, end="")
    return 0


def _cozyla_check(titles: bool, fields: bool = False) -> int:
    import asyncio

    from themi.modules.settings import SettingsProblem, read_settings
    from themi.settings import Settings
    from themi_cozyla.connector import CozylaClient, CozylaError
    from themi_cozyla.connector.check import check
    from themi_cozyla.settings import CozylaSettings

    settings = Settings.load()
    try:
        config = read_settings(CozylaSettings, settings.environment, {}, "cozyla_todos").config()
    except SettingsProblem as exc:
        print("; ".join(exc.problems), file=sys.stderr)
        return 1
    if config is None:
        print("Set COZYLA_EMAIL and COZYLA_PASSWORD in .env first.", file=sys.stderr)
        return 1
    family = _store().get_family()
    client = CozylaClient(config, timezone=family.timezone if family else "UTC")

    async def run() -> str:
        try:
            return await check(client, titles=titles, fields=fields)
        finally:
            await client.aclose()

    try:
        print(asyncio.run(run()))
    except CozylaError as exc:
        print(f"Cozyla check failed: {exc}", file=sys.stderr)
        return 1
    return 0


def _keep(command: str, name: str, list_name: str) -> int:
    import asyncio
    from getpass import getpass

    from themi.accounts import AccountsError
    from themi_home.connectors.gkeep import GKeepAccount, KeepError, exchange_token, installed
    from themi_home.keep_groceries import KeepLinks, run_keep_link

    store = _store()
    member = store.member_by_name(name)
    if member is None:
        raise AccountsError(f"there's no member called {name}")
    links = KeepLinks(store.db, store.cipher)
    if command == "unlink":
        gone = links.unlink(member)
        print(
            f"Forgot {member.name}'s Google Keep." if gone else f"{member.name} hadn't linked Keep."
        )
        return 0
    if not installed():  # F83g: before they go and fetch a cookie that works once
        print(
            "Google Keep is not in this install: the gkeepapi library is missing (the keep "
            "extra, or a Themi image built with it).",
            file=sys.stderr,
        )
        if any(linked.member_id == member.id for linked in links.all()):
            print(
                f"{member.name}'s Keep list is linked already, and is read once it's there.",
                file=sys.stderr,
            )
        return 1
    try:
        asyncio.run(
            run_keep_link(
                links,
                member,
                list_name,
                lambda q: _ask(q, None),
                lambda q: getpass(f"{q}: "),
                exchange_token,
                GKeepAccount,
                print,
            )
        )
    except KeepError as exc:
        print(f"Keep wasn't linked: {exc}", file=sys.stderr)
        return 1
    return 0


def _tuya_capture(out: str) -> int:
    import asyncio
    from pathlib import Path

    from themi_home.connectors.tuya import TuyaAccount, TuyaConfig, TuyaError, TuyaWatcher
    from themi_home.connectors.tuya.watch import write_captures
    from themi_home.machines import Machines

    store = _store()
    watcher = TuyaWatcher(store, TuyaAccount(store.db, store.cipher, TuyaConfig()), Machines(store))
    if not watcher.account.linked():
        print("Link Tuya on the website's Accounts page first.", file=sys.stderr)
        return 1
    folder = Path(out)

    async def run() -> list[Path]:
        try:
            return await write_captures(watcher, folder)
        finally:
            await watcher.account.close()

    try:
        written = asyncio.run(run())
    except TuyaError as exc:
        print(f"Tuya capture failed: {exc}", file=sys.stderr)
        return 1
    for path in written:
        print(f"Wrote {path}")
    if not written:
        print("Tuya is linked, but it has no devices.")
    return 0


def _catgenie_capture(out: str) -> int:
    import asyncio
    from pathlib import Path

    from themi_home.connectors.catgenie import (
        CatGenieAccount,
        CatGenieConfig,
        CatGenieError,
        CatGenieWatcher,
    )
    from themi_home.connectors.catgenie.watch import write_captures
    from themi_home.machines import Machines

    store = _store()
    watcher = CatGenieWatcher(
        store, CatGenieAccount(store.db, store.cipher, CatGenieConfig()), Machines(store)
    )
    if not watcher.account.linked():
        print("Link the litter box on the website's Accounts page first.", file=sys.stderr)
        return 1

    async def run() -> Path:
        try:
            return await write_captures(watcher, Path(out))
        finally:
            await watcher.account.close()

    try:
        written = asyncio.run(run())
    except CatGenieError as exc:
        print(f"CatGenie capture failed: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {written}")
    return 0


def _email_try_link(email_id: int | None, member_id: int | None) -> int:
    """F58a: the signed try-out page for an email notice (the newest the member got)."""
    from themi.channels.messages import Messages
    from themi.settings import Settings
    from themi.web import site_base_url
    from themi_google.email_buttons import OPEN_PATH, OPEN_PURPOSE
    from themi_google.web.open_email import TRY_PATH

    store = _store()
    if email_id is None:
        sent = Messages(store.db)
        row = (
            sent.last(about="email-urgent:")
            if member_id is None
            else sent.last(about="email-urgent:", member_id=member_id)
        )
        if row is None:
            print("No email notice has gone out yet.", file=sys.stderr)
            return 1
        email_id = int(str(row["dedupe_key"]).split(":")[1])
    settings = Settings.load()
    base = site_base_url(settings.public_url, settings.http_host, settings.http_port)
    signature = store.cipher.sign(OPEN_PURPOSE, str(email_id))
    print(f"{base.rstrip('/')}{OPEN_PATH}{email_id}{TRY_PATH}?s={signature}")
    return 0


def _ask(question: str, default: str | None) -> str:
    suffix = f" [{default}]" if default else ""
    return input(f"{question}{suffix}: ")


def main(argv: Sequence[str] | None = None) -> int:
    from themi.accounts import AccountsError, Role
    from themi.accounts.setup import pairing_instructions, run_init, run_invite
    from themi.backup import BackupError, FolderError, S3Error
    from themi.settings import Settings, SettingsError
    from themi.storage.secrets import DecryptionError

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command not in ("keygen", "restore"):  # TP3: restoring is asked for by hand
            _keep_home()
        if args.command == "keygen":
            print(generate_key())
        elif args.command == "init":
            run_init(_store(), _ask, print, _bot_username(), _site())
        elif args.command == "invite":
            role = Role.ADMIN if args.admin else Role.MEMBER
            member, code = run_invite(_store(), args.name, role)
            print(pairing_instructions(member, code, _bot_username(), _site()))
        elif args.command == "child":
            print(_add_child(args.name, args.born, args.called, args.pronouns, args.guardian))
        elif args.command == "run":
            _run()
        elif args.command == "config":
            print(config_report(Settings.load()))
        elif args.command == "login-link":
            print(_login_link(args.name))
        elif args.command == "picture":
            return _picture(args.kind, args.member, args.day, args.out, args.who, args.with_chores)
        elif args.command == "feedback":
            return _feedback(args.all, args.done, args.wrong_tool, args.not_wrong, args.pictures)
        elif args.command == "energy" and args.energy_command == "check":
            return _energy_check(args.days)
        elif args.command == "energy":
            return _energy_relearn(args.force)
        elif args.command == "backup":
            _use_folder() if args.use_folder else _backup(args.list)
        elif args.command == "restore":
            _restore(args.snapshot, args.dry_run, args.yes)
        elif args.command == "cozyla":
            return _cozyla_check(args.titles, args.fields)
        elif args.command == "keep":
            return _keep(args.keep_command, args.name, getattr(args, "list", ""))
        elif args.command == "tuya":
            return _tuya_capture(args.out)
        elif args.command == "catgenie":
            return _catgenie_capture(args.out)
        elif args.command == "email":
            return _email_try_link(args.email_id, args.member)
        else:
            parser.print_help()
    except (
        SettingsError, AccountsError, BackupError, FolderError, S3Error, DecryptionError,
    ) as exc:  # fmt: skip
        print(exc, file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled; nothing was saved.", file=sys.stderr)
        return 1
    return 0


def _instance_config(settings: Settings, db: Database) -> InstanceConfig:
    """themi.toml. With none, an install from before the setup portal (it has a family) is
    the family template, as it always was. A new Themi (no family yet) starts with only
    the core and the web chat, and the file is written so it stays that way once claimed:
    the admin builds it up on the Modules page."""
    from themi.config import (
        InstanceConfig,
        beside_database,
        config_path,
        load_config,
        write_config,
    )

    env = settings.environment or None
    path = config_path(env)
    if path is None and db.one("SELECT 1 FROM family WHERE id = 1") is None:
        path = beside_database(env)
        write_config(InstanceConfig(template="empty", added=("web_chat",)), path)
        log.info("A new Themi: it starts with only its core and the web chat (%s)", path)
    return load_config(path)


def _chat_in_the_simulator(config: InstanceConfig) -> InstanceConfig:
    """SL5: on the fakes, people chat through the simulator, which plays Telegram. A setup
    whose chat is Slack (the work template's) or Discord chats there instead; they have no
    fake to run against outside the tests."""
    from dataclasses import replace

    from themi.config import load_template

    names = (set(load_template(config.template).modules) | set(config.added)) - set(config.removed)
    others = {"slack", "discord"} & names
    if not others:
        return config
    chat = () if "telegram" in names else ("telegram",)
    return replace(
        config,
        added=(*(n for n in config.added if n not in others), *chat),
        removed=(*config.removed, *sorted(others)),
    )
