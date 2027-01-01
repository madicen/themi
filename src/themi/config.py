"""An instance's choices: its template and modules (CR5a).

`themi.toml` holds choices and plain settings; secrets stay in `.env`. With no file,
Themi is the family template, built from today's environment variables, so an existing
install changes nothing. A new Themi (no family yet) gets a file instead: the empty
template and the web chat (`themi run` writes it; the setup portal plan).

    template = "family"
    modules = ["-safeway", "+travel"]   # leave one out, add one

    [workspace]                          # CR9
    name = "The Madicens"

    [module.gmail]                       # CR5b: a module's own settings

    [core]                               # SP2: the core's settings the website sets
    public_url = "https://themi.example.ts.net"

SP2: Themi writes this file itself when an admin changes something on the Modules page
(`write_config`), next to the database unless it was read from somewhere else.
"""

from __future__ import annotations

import inspect
import json
import os
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from importlib import resources
from importlib.metadata import entry_points
from pathlib import Path
from typing import TYPE_CHECKING, Any

from themi.accounts.together import or_list
from themi.modules import LibraryMissing, Module, ModuleSetup, StartReport
from themi.modules.hubs import needs_of, services, services_for, with_hubs, with_split
from themi.modules.settings import SettingsProblem
from themi.outside import keeps_off, why_off
from themi.settings import Settings, SettingsError

if TYPE_CHECKING:
    from themi.core.tools import ToolGroup
    from themi.storage.secrets import Secret

ENTRY_POINTS = "themi.modules"
DEFAULT_PATHS = (Path("/data/themi.toml"), Path("themi.toml"))
# The core settings themi.toml may hold: SP2's address, and TP2's Private
CORE_KEYS = {"public_url", "private"}


@dataclass(frozen=True)
class RoleSpec:
    """CR9: a role a template's members can have: whether it's an admin's, and which
    modules' tools it may use ("*": every module's)."""

    name: str
    admin: bool = False
    modules: tuple[str, ...] = ("*",)

    def allowed(self, installed: Iterable[str] = ()) -> set[str] | None:
        """The modules this role may use, or None for all of them. MP5: `"*"` with
        `"-name"` entries is every module in `installed` but those."""
        if "*" not in self.modules:
            return {m for m in self.modules if not m.startswith("-")}
        left_out = {m[1:] for m in self.modules if m.startswith("-")}
        return set(installed) - left_out if left_out else None


@dataclass(frozen=True)
class Template:
    name: str
    modules: tuple[str, ...]
    persona: str = ""  # CR8a: the system prompt's opening
    prompt: dict[str, str] = field(default_factory=dict)  # rewordings by fragment key
    roles: dict[str, RoleSpec] = field(default_factory=dict)  # CR9: by role name
    tools: dict[str, dict[str, Any]] = field(default_factory=dict)  # CR12: tool rewordings
    groups: dict[str, str] = field(default_factory=dict)  # CR12: group descriptions
    swaps: dict[str, str] = field(default_factory=dict)  # TP6: phrases said another way
    # TP5: on the picker: its title, who it's for in a sentence, and its place there
    title: str = ""
    who: str = ""
    order: int = 1000
    words: str = ""  # what the pages call its people and their home (`themi.web.site`)


@dataclass(frozen=True)
class InstanceConfig:
    template: str = "family"
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    workspace: dict[str, Any] = field(default_factory=dict)
    sections: dict[str, dict[str, Any]] = field(default_factory=dict)
    path: Path | None = None  # where it was read from; None for the default
    core: dict[str, Any] = field(default_factory=dict)  # SP2: public_url
    # MP5: the template's roles' module lists, as changed on the Modules page
    roles: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def private(self) -> bool:
        """TP2: nothing leaves the home. Off unless an admin turned it on."""
        return bool(self.core.get("private", False))


def config_path(env: dict[str, str] | None = None) -> Path | None:
    env = dict(os.environ) if env is None else env
    if named := env.get("THEMI_CONFIG", "").strip():
        path = Path(named)
        if not path.exists():
            raise SettingsError(
                f"Themi can't start:\n  - THEMI_CONFIG names {path}, which isn't there"
            )
        return path
    beside = beside_database(env)
    return next((p for p in (beside, *DEFAULT_PATHS) if p.exists()), None)


def beside_database(env: dict[str, str] | None = None) -> Path:
    """SP2: themi.toml next to the database (/data/themi.toml in the container), where
    Themi writes it when nothing says otherwise."""
    env = dict(os.environ) if env is None else env
    return Path(env.get("THEMI_DB_PATH", "").strip() or "data/themi.db").parent / "themi.toml"


def write_path(config: InstanceConfig, env: dict[str, str] | None = None) -> Path:
    """Where the Modules page writes: where the config was read from, else next to the
    database."""
    return config.path or beside_database(env)


def as_toml(config: InstanceConfig) -> str:
    """The config as themi.toml, in the order people read it. Secrets are never here."""
    lines = [
        "# What this Themi is made of. Themi writes this file when an admin changes something",
        "# on the Modules page; secrets are kept encrypted in the database instead.",
        f"template = {json.dumps(config.template)}",
    ]
    changes = [f"+{n}" for n in config.added] + [f"-{n}" for n in config.removed]
    if changes:
        lines.append(f"modules = {json.dumps(changes)}")
    for title, table in (("core", config.core), ("workspace", config.workspace)):
        if table:
            lines += ["", f"[{title}]"]
            lines += [f"{key} = {_toml_value(value)}" for key, value in table.items()]
    for name, values in config.sections.items():
        if values:
            lines += ["", f"[module.{name}]"]
            lines += [f"{key} = {_toml_value(value)}" for key, value in values.items()]
    for role, modules in config.roles.items():  # MP5
        lines += ["", f"[roles.{role}]", f"modules = {_toml_value(modules)}"]
    return "\n".join(lines) + "\n"


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, list | tuple):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return json.dumps(str(value))  # a TOML basic string is JSON's string


def write_config(config: InstanceConfig, path: Path) -> None:
    """Write themi.toml whole or not at all: a temporary file beside it, flushed to disk,
    then renamed over it. A crash leaves the old file (and perhaps a stray temporary)."""
    text = as_toml(config)
    parse_config(tomllib.loads(text), path)  # never write a file Themi couldn't read back
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    with open(temp, "w") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    try:
        os.replace(temp, path)
    except OSError:
        temp.unlink(missing_ok=True)
        raise


def load_config(path: Path | None) -> InstanceConfig:
    if path is None:
        return InstanceConfig()
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SettingsError(f"Themi can't start:\n  - {path} can't be read: {exc}") from exc
    return parse_config(data, path)


def parse_config(data: dict[str, Any], path: Path | None = None) -> InstanceConfig:
    problems = []
    unknown = set(data) - {"template", "modules", "workspace", "module", "core", "roles"}
    if unknown:
        problems.append(f"{', '.join(sorted(unknown))} isn't something themi.toml sets")
    template = data.get("template", "family")
    if not isinstance(template, str) or not template:
        problems.append('template is a name, like "family"')
    changes = data.get("modules", [])
    added, removed = [], []
    if not isinstance(changes, list):
        changes = [changes]
    for change in changes:
        if isinstance(change, str) and change[:1] in "+-" and len(change) > 1:
            (added if change[0] == "+" else removed).append(change[1:])
        else:
            problems.append(f'modules lists "+name" or "-name", not {change!r}')
    raw_sections = data.get("module", {})
    sections: dict[str, dict[str, Any]] = {}
    if isinstance(raw_sections, dict):
        for name, value in raw_sections.items():
            if isinstance(value, dict):
                sections[name] = value
            else:
                problems.append(f"[module.{name}] is a section of settings")
    workspace = data.get("workspace", {})
    core = data.get("core", {})
    if not isinstance(core, dict):
        problems.append("[core] is a section of settings")
        core = {}
    elif unknown_core := set(core) - CORE_KEYS:
        problems.append(f"[core] has {', '.join(sorted(unknown_core))}, which it doesn't set")
    elif not isinstance(core.get("private", False), bool):
        problems.append("[core] private is true or false")
    roles: dict[str, tuple[str, ...]] = {}
    raw_roles = data.get("roles", {})
    if isinstance(raw_roles, dict):
        for role, value in raw_roles.items():
            listed = value.get("modules") if isinstance(value, dict) else None
            if isinstance(listed, list) and all(isinstance(m, str) for m in listed):
                roles[role] = tuple(listed)
            else:
                problems.append(f'[roles.{role}] has modules = ["name", ...]')
    else:
        problems.append("[roles.<name>] are sections")
    if problems:
        where = f" in {path}" if path else ""
        raise SettingsError(f"Themi can't start{where}:\n  - " + "\n  - ".join(problems))
    return InstanceConfig(
        template, tuple(added), tuple(removed), dict(workspace), sections, path, dict(core), roles
    )


def with_roles(template: Template, config: InstanceConfig) -> Template:
    """MP5: the template with themi.toml's role lists in place of its own."""
    if not config.roles:
        return template
    roles = {
        name: replace(spec, modules=config.roles.get(name, spec.modules))
        for name, spec in template.roles.items()
    }
    return replace(template, roles=roles)


def available_modules() -> dict[str, type[Module]]:
    """Every module installed in this Python, by name."""
    found: dict[str, type[Module]] = {}
    for entry in entry_points(group=ENTRY_POINTS):
        cls = entry.load()
        if getattr(cls, "name", None) != entry.name:
            raise SettingsError(f"module entry {entry.name} loads a module named {cls.name}")
        found[entry.name] = cls
    return found


TEMPLATE_ENTRY_POINTS = "themi.templates"


@cache
def template_packages() -> dict[str, str]:
    """CR10b2: each installed template's package, by name: a pack ships its own (the
    family's is the home pack's), through the `themi.templates` entry points. Read once:
    what's installed doesn't change while Themi runs, and reading it goes over every
    installed package (AR1a)."""
    return {e.name: e.value for e in entry_points(group=TEMPLATE_ENTRY_POINTS)}


def load_template(name: str) -> Template:
    package = template_packages().get(name)
    if package is None:
        raise SettingsError(f"Themi can't start:\n  - there's no template called {name}")
    files = resources.files(package)
    data = tomllib.loads(files.joinpath(f"{name}.toml").read_text())
    # TP6: words several templates share ("alone.words.toml"), under the template's own
    shared: dict[str, Any] = {}
    if wording := data.get("wording"):
        shared = tomllib.loads(files.joinpath(f"{wording}.words.toml").read_text())
    return Template(
        data.get("name", name),
        tuple(data.get("modules", [])),
        data.get("persona", "").lstrip("\n"),
        {**shared.get("prompt", {}), **data.get("prompt", {})},
        {
            role: RoleSpec(role, bool(spec.get("admin", False)), tuple(spec.get("modules", ["*"])))
            for role, spec in data.get("roles", {}).items()
        },
        {**shared.get("tools", {}), **data.get("tools", {})},
        {
            name: str(g.get("description", ""))
            for name, g in {**shared.get("groups", {}), **data.get("groups", {})}.items()
        },
        {**data.get("swaps", {}), **shared.get("swaps", {})},
        data.get("title", ""),
        data.get("who", ""),
        int(data.get("order", 1000)),
        data.get("words", ""),
    )


def installed_templates() -> list[Template]:
    """TP5: every template installed, in the picker's order."""
    found = [load_template(name) for name in template_packages()]
    return sorted(found, key=lambda t: (t.order, t.title))


def template_title(name: str) -> str:
    """What a page calls the template; its name when it isn't installed."""
    return (load_template(name).title if name in template_packages() else "") or name


def template_problems(template: Template, known: Mapping[str, type[Module]]) -> list[str]:
    """TP5: what would keep a template from being a Themi someone can start with."""
    listed = template.modules
    out = [f"there's no module called {n}" for n in listed if n not in known]
    modules = [(n, known[n]) for n in listed if n in known]
    out += [
        f"{n} needs {r}" for n, _ in modules for r in needs_of(n, known, listed) if r not in listed
    ]
    out += [f"{n} is listed twice" for n in dict.fromkeys(listed) if listed.count(n) > 1]
    kinds = {cls.kind for _, cls in modules}
    if "ai" not in kinds:
        out.append("it has no AI provider")
    if "channel" not in kinds:
        out.append("it has no way to chat")
    if not any(role.admin for role in template.roles.values()):
        out.append("it has no admin's role")
    if all(role.admin for role in template.roles.values()):
        out.append("it has no member's role")
    out += [f"it has no {part}" for part in ("title", "who", "persona")
            if not getattr(template, part).strip()]  # fmt: skip
    return out


def on_clients(clients: Mapping[str, Sequence[object]], template: str = "family") -> list[Module]:
    """AR5a: the template's modules, built on these clients instead of from settings: how
    the tests and `make dev` put a Themi on fakes. `clients`: what a module's constructor
    takes, by its name ({"travel": (a TravelClient,)}). One that needs a client and isn't
    given it isn't set up, and is left out with what requires it, as in a real start. A
    module given here that the template doesn't have comes last, as one that's added does."""
    known = available_modules()
    names = with_split(load_template(template).modules, known)  # as a real start does
    built: dict[str, Module] = {}
    for name in with_hubs((*names, *(n for n in clients if n not in names)), known):
        cls = known[name]
        if name in clients:
            built[name] = cls(*clients[name])
        elif not _needs_a_client(cls):
            built[name] = cls()
    while missing := [
        n
        for n, m in built.items()
        if any(r not in built for r in m.requires)
        or _unserved(n, built, known)
        or _unwritable(n, built, known)
    ]:
        for name in missing:
            del built[name]
    return list(built.values())


def _unserved(name: str, built: Mapping[str, Module], known: Mapping[str, type[Module]]) -> bool:
    """IN3b: a hub with none of its services on."""
    choice = services(name, known)
    return bool(choice) and not any(n in built for n in choice)


def _unwritable(name: str, built: Mapping[str, Module], known: Mapping[str, type[Module]]) -> bool:
    """IN9c: it writes through a hub, and none of the hub's services that are on can be
    written to."""
    writes = known[name].writes if name in known else ()
    return any(not any(n in built for n in services_for(name, hub, known)) for hub in writes)


def _needs_a_client(cls: type[Module]) -> bool:
    taken = inspect.signature(cls).parameters.values()
    return any(
        p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        for p in taken
    )


def resolve_modules(
    config: InstanceConfig,
    settings: Settings,
    known: dict[str, type[Module]] | None = None,
    given: dict[str, Module] | None = None,
    stored: dict[str, dict[str, Secret]] | None = None,
) -> list[Module]:
    """The template's modules with the file's changes, each built from the settings.

    A template module that isn't set up (`build` gives None) is left out quietly, and so is
    anything of the template's that then lacks a module it requires: that's a connector
    nobody has configured. A module the file adds must be known and set up, and must have
    what it requires; a module the file removes mustn't be needed by another. Otherwise
    Themi says so and stops. `themi run` uses `resolve_start` instead (SP1), which leaves
    such a module off and starts.
    `given`: modules already built, by name (the simulator's, on its fakes); one not given
    isn't set up."""
    modules, report = _resolve(config, settings, known, given, {}, stored, tolerant=False)
    if report.problems:
        raise SettingsError("Themi can't start:\n  - " + "\n  - ".join(report.problems))
    return modules


def resolve_start(
    config: InstanceConfig,
    settings: Settings,
    known: dict[str, type[Module]] | None = None,
    given: dict[str, Module] | None = None,
    unavailable: dict[str, str] | None = None,
    stored: dict[str, dict[str, Secret]] | None = None,
) -> tuple[list[Module], StartReport]:
    """SP1: as `resolve_modules`, but a module's problem leaves it (and what needs it) off
    and is said in the report, and Themi starts. Only a problem with themi.toml itself (a
    module or template that isn't installed, a section for nothing) still stops it.
    `unavailable`: modules the runner knows can't run here, with why (Telegram with no
    token). `stored`: the secrets kept on the Modules page, by module and field (SP2)."""
    return _resolve(config, settings, known, given, unavailable or {}, stored, tolerant=True)


def _resolve(
    config: InstanceConfig,
    settings: Settings,
    known: dict[str, type[Module]] | None,
    given: dict[str, Module] | None,
    unavailable: dict[str, str],
    stored: dict[str, dict[str, Secret]] | None,
    *,
    tolerant: bool,
) -> tuple[list[Module], StartReport]:
    known = available_modules() if known is None else known
    template = load_template(config.template)
    problems = []
    for name in (*config.added, *config.removed):
        if name not in known:
            problems.append(f"there's no module called {name}")
    for name in template.modules:
        if name not in known:
            problems.append(f"the {template.name} template names {name}, which isn't installed")
    for name in config.sections:  # CR5b: a section is a module's own settings
        if name not in known:
            problems.append(f"[module.{name}]: there's no module called {name}")
        elif known[name].settings is None:
            problems.append(f"[module.{name}]: {name} has no settings of its own")
    if problems:  # themi.toml itself is wrong: that stops Themi either way
        raise SettingsError("Themi can't start:\n  - " + "\n  - ".join(problems))
    report = StartReport(
        template=template.name,
        ai_choices=tuple(sorted(n for n, cls in known.items() if cls.kind == "ai")),
    )

    def kind(name: str) -> str:
        return known[name].kind if name in known else "feature"

    report.private = config.private  # TP2
    for name in config.removed:
        report.note(name, "off", kind(name), "removed in themi.toml")
    names = [n for n in template.modules if n not in config.removed]
    names += [n for n in config.added if n not in names]
    names = with_split(names, known, (*config.added, *config.removed), config.removed)  # IN9c
    names = with_hubs(names, known)  # IN3b: never listed, on whenever a service of it is
    shared: dict[str, object] = {}  # one store of shared objects for every module
    built: dict[str, Module] = {}
    for name in names:
        if config.private and keeps_off(known[name]):  # TP2: before anything is built
            report.note(name, "private", kind(name), why_off(known[name]))
            continue
        if name in unavailable:
            report.note(name, "not_set_up", kind(name), unavailable[name], warn=True)
            continue
        setup = ModuleSetup(
            settings,
            config.sections.get(name),
            shared,
            module=name,
            sections=config.sections,
            stored=stored,
        )
        try:
            # CR16: `given` is modules built already (the simulator's, on its fakes); one
            # themi.toml adds that isn't among them (the wall, turned on on the Modules page
            # in `make dev`) is built as usual
            if given is not None and (name in given or name not in config.added):
                module = given.get(name)
            else:
                module = known[name].build(setup)
        except SettingsProblem as exc:  # CR5b: its settings, in the person's words
            report.problems.extend(exc.problems)
            report.note(name, "failed", kind(name), "; ".join(exc.problems))
            continue
        except LibraryMissing as exc:  # its optional extra isn't installed: not a settings gap
            report.note(name, "needs_library", kind(name), str(exc), warn=name in config.added)
            continue
        except Exception as exc:
            if not tolerant:
                raise
            report.note(name, "failed", kind(name), f"it couldn't be set up: {exc}")
            continue
        if module is None:
            if name in config.added:
                report.problems.append(
                    f"{name} is added in themi.toml, but its settings aren't there"
                )
                report.note(name, "not_set_up", kind(name), "added, but its settings aren't there")
            else:
                report.note(name, "not_set_up", kind(name), "its settings aren't there")
        else:
            built[name] = module
    changed = True
    while changed:  # leave out what requires a module that isn't set up
        changed = False
        for name, module in list(built.items()):
            if _unserved(name, built, known):
                held = [n for n in services(name, known) if report.state(n) == "private"]
                why = f"it needs {', '.join(held)}" if held else "none of its services is on"
                report.note(name, "private" if held else "off", kind(name), why)
                del built[name]
                changed = True
                continue
            missing = [r for r in module.requires if r not in built]
            if not missing and _unwritable(name, built, known):  # IN9c
                missing = [
                    h for h in module.writes if not {*services_for(name, h, known)} & {*built}
                ]
            if not missing:
                continue
            held = [r for r in missing if report.state(r) == "private"]
            # IN3b: a hub in the words of what a person turns on for it
            of_hub = {r: services_for(name, r, known) for r in missing}
            removed = [r for r in missing if {r, *of_hub[r]} & set(config.removed)]
            words = {r: or_list(of_hub[r]) if of_hub[r] else r for r in missing}
            if held:  # TP2: Private's doing, so it's no problem with themi.toml
                report.note(
                    name, "private", kind(name), f"it needs {', '.join(words[r] for r in held)}"
                )
                del built[name]
                changed = True
                continue
            if removed:
                gone = ", ".join(words[r] for r in removed)
                report.problems.append(f"{name} needs {gone}, which themi.toml removes")
                reason = f"it needs {gone}, which themi.toml removes"
            else:
                needed = ", ".join(words.values())
                if name in config.added:
                    report.problems.append(f"{name} needs {needed}, which isn't set up")
                reason = f"it needs {needed}, which isn't on"
            report.note(name, "off", kind(name), reason)
            del built[name]
            changed = True
    for name, module in built.items():
        report.note(name, "on", known[name].kind if name in known else type(module).kind)
    report.modules = {  # in the order considered: removed first, then the list's order
        **{n: s for n, s in report.modules.items() if n in config.removed},
        **{n: report.modules[n] for n in names if n in report.modules},
    }
    if not report.problems and not report.has_ai():  # CR19
        providers = ", ".join(report.ai_choices)
        report.problems.append(f"a Themi needs at least one AI provider: add one of {providers}")
    report.problems = sorted(set(report.problems))
    return [built[n] for n in names if n in built], report


def all_groups(known: dict[str, type[Module]] | None = None) -> list[ToolGroup]:
    """CR10b1: every tool group the installed modules know, the core's settings group with
    them, in the order they're offered: for reading old replies, which were offered these."""
    from themi.core.tools import SETTINGS

    known = available_modules() if known is None else known
    found = {SETTINGS.name: SETTINGS}
    for cls in known.values():
        for group in cls.tool_groups:
            found.setdefault(group.name, group)
    return sorted(found.values(), key=lambda g: g.order)


def any_group_of(tool: str) -> str:
    """The group a tool is in among every known group, or "core"."""
    return next((g.name for g in all_groups() if tool in g.tools), "core")
