"""SP5: what a change on the Modules page means, before it's made.

The draft says which modules are turned on or off relative to the template (or, when it
switches template, relative to the new one). From it and the current config:

- `chosen`: the modules asked for: the template's with the changes, in order;
- `desired`: those this Themi will have after a restart: all of them, unless Private (TP2)
  keeps some off (`held`, `why_held`);
- `turn_on`: a module and what it needs that isn't there yet;
- `turn_off`: a module and everything that needs it;
- `turn_on_many`, `turn_off_many` (MP2): the same for a group, with what was turned on only
  for something going now ("no longer needed") and the last AI provider kept;
- `switch_template`: what a new template turns off (and what each takes with it) and on;
- `as_config`: the config the draft makes, for SP6 to write.

Nothing here touches the database: the page asks, shows, and only then saves the draft.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from themi.modules.base import Module
from themi.modules.hubs import services_for, with_split
from themi.modules.store import Draft
from themi.outside import keeps_off, why_off

if TYPE_CHECKING:
    from themi.config import InstanceConfig

Templates = Callable[[str], tuple[str, ...]]  # a template's name -> its modules
# MP5: a template's name -> each role's module list ("*", or names; "-name" leaves one out)
TemplateRoles = Callable[[str], dict[str, tuple[str, ...]]]


@dataclass(frozen=True)
class Change:
    """What one switch would do: the modules turned on (the one asked for last) or off (the
    one asked for first)."""

    on: tuple[str, ...] = ()
    off: tuple[str, ...] = ()
    # MP2: why each turned on is on ("asked", or "needed by <name>")
    why: tuple[tuple[str, str], ...] = ()
    # MP2: on only because something going now needed it, and nothing staying does
    spare: tuple[str, ...] = ()
    # MP2: asked to go but staying, with the reason (the last AI provider)
    kept: tuple[tuple[str, str], ...] = ()
    # TP2: asked to come on, but Private keeps them off, with why
    held: tuple[tuple[str, str], ...] = ()


ASKED = "asked"
WEB_CHAT = "web_chat"
LAST_AI = "Themi needs at least one AI provider to answer, so this one stays on."


@dataclass(frozen=True)
class TemplateSwitch:
    template: str
    off: tuple[tuple[str, tuple[str, ...]], ...] = ()  # each turned off, and what goes with it
    on: tuple[str, ...] = ()
    held: tuple[str, ...] = ()  # TP2: the new template's that Private keeps off
    private: bool = False  # TP5: as it would be with Private on


@dataclass
class Planner:
    config: InstanceConfig
    known: dict[str, type[Module]]
    template_modules: Templates
    draft: Draft = field(default_factory=Draft)
    # MP2: why each module that's on now came on, kept past restarts (`module_reasons`)
    reasons: dict[str, str] = field(default_factory=dict)
    template_roles: TemplateRoles = field(default=lambda _name: {})

    # ----- what the Themi will be -------------------------------------------------------

    @property
    def template(self) -> str:
        return self.draft.template or self.config.template

    def base(self) -> list[str]:
        """The modules before the draft's switches: the new template's whole, or the
        current template with themi.toml's changes."""
        if self.draft.template:
            return with_split(self.template_modules(self.draft.template), self.known)
        names = [
            n for n in self.template_modules(self.config.template) if n not in self.config.removed
        ]
        names += [n for n in self.config.added if n not in names]
        said = (*self.config.added, *self.config.removed)
        return with_split(names, self.known, said, self.config.removed)  # IN9c

    def chosen(self) -> list[str]:
        names = [n for n in self.base() if self.draft.modules.get(n, True)]
        return names + [n for n, on in self.draft.modules.items() if on and n not in names]

    def desired(self) -> list[str]:
        return [n for n in self.chosen() if not self.why_held(n)]

    # ----- TP2: Private -------------------------------------------------------------------

    @property
    def private(self) -> bool:
        """Whether Private is on, as it will be after a restart."""
        return self.config.private if self.draft.private is None else self.draft.private

    def held(self) -> list[str]:
        """The modules asked for that Private keeps off. They stay asked for, so lifting
        Private finds them."""
        return [n for n in self.chosen() if self.why_held(n)]

    def why_held(self, name: str) -> str:
        """Why Private keeps `name` off ("it contacts Google", "it needs Gmail, which
        contacts Google"); empty when it doesn't, or isn't on."""
        return self.contacts(name) if self.private else ""

    def contacts(self, name: str) -> str:
        """What Private would keep `name` off for; empty when it could stay on."""
        for need in (name, *reversed(self.needs(name))):
            if need in self.known and keeps_off(self.known[need]):
                why = why_off(self.known[need])
                if need == name:
                    return why
                return f"it needs {self.known[need].title or need}, and {why}"
        return ""

    def set_private(self, on: bool) -> None:
        self.draft.private = None if on == self.config.private else on

    # ----- dependencies -------------------------------------------------------------------

    def needs(self, name: str, without: Collection[str] = ()) -> list[str]:
        """Everything `name` requires, deepest first. For a hub (IN3b), one of its services:
        one that's on, if one is, and can do without the modules in `without`."""
        out: list[str] = []

        def direct(n: str) -> list[str]:
            found = []
            for need in self.known[n].requires if n in self.known else ():
                choice = services_for(n, need, self.known)
                if n in choice:
                    continue  # its own hub comes with it
                if len(choice) > 1:
                    on = set(self.chosen())
                    choice.sort(key=lambda s: (s not in on, not self._stands(s, without)))
                found.append(choice[0] if choice else need)
            return found

        def visit(n: str) -> None:
            for need in direct(n):
                if need not in out:
                    visit(need)
                    out.append(need)

        visit(name)
        return out

    def _stands(self, name: str, without: Collection[str]) -> bool:
        return not {name, *self.needs(name, without)} & set(without)

    def needed_by(self, name: str, among: Iterable[str], going: Collection[str] = ()) -> list[str]:
        """The modules in `among` that need `name`, directly or through another. `going`:
        others going too, which can't stand in for it."""
        without = {name, *going}
        return [n for n in list(among) if n != name and name in self.needs(n, without)]

    # ----- changes ------------------------------------------------------------------------

    def reason(self, name: str) -> str:
        """Why `name` is on: the draft's word, then the kept one; template modules and
        anything older count as asked."""
        return self.draft.reasons.get(name) or self.reasons.get(name) or ASKED

    def turn_on(self, name: str) -> Change:
        return self.turn_on_many([name])

    def turn_on_many(self, names: Iterable[str]) -> Change:
        """The modules in `names` and what they need that isn't on yet, each after what it
        needs. A requirement is on because of the first module asked that needs it."""
        desired = set(self.desired())
        on: list[str] = []
        why: dict[str, str] = {}
        held: list[tuple[str, str]] = []
        for name in names:
            if reason := self.why_held(name):  # TP2
                held.append((name, reason))
                continue
            for need in self.needs(name):
                if need not in desired and need not in on:
                    on.append(need)
                    why[need] = f"needed by {name}"
            if name not in desired and name not in on:
                on.append(name)
            if name not in desired or self.reason(name) != ASKED:
                why[name] = ASKED  # asked for, even if something else needed it first
        return Change(on=tuple(on), why=tuple(why.items()), held=tuple(held))

    def turn_off(self, name: str) -> Change:
        return self.turn_off_many([name])

    def turn_off_many(self, names: Iterable[str]) -> Change:
        """The modules in `names` that are on and everything that needs them; what was on
        only for one of those and is needed by nothing staying (`spare`); and the last AI
        provider, kept."""
        desired = self.desired()
        names, off = list(names), []
        for name in names:
            if name in desired and name not in off:
                off.append(name)
                off += [n for n in self.needed_by(name, desired, names) if n not in off]
        kept: list[tuple[str, str]] = []
        staying_ai = [n for n in desired if n not in off and self._is_ai(n)]
        if not staying_ai:
            last = next((n for n in off if self._is_ai(n)), None)
            if last is not None:
                off.remove(last)
                kept.append((last, LAST_AI))
        return Change(off=tuple(off), spare=tuple(self._spare(off, desired)), kept=tuple(kept))

    def _is_ai(self, name: str) -> bool:
        return name in self.known and self.known[name].kind == "ai"

    def _spare(self, off: list[str], desired: list[str]) -> list[str]:
        """Modules on only because something in `off` (or already spare) needed them, that
        nothing staying needs."""
        gone = set(off)
        spare: list[str] = []
        changed = True
        while changed:
            changed = False
            staying = [n for n in desired if n not in gone]
            for n in staying:
                why = self.reason(n)
                if not why.startswith("needed by "):
                    continue
                if why.removeprefix("needed by ") not in gone:
                    continue
                if any(n in self.needs(other) for other in staying if other != n):
                    continue
                gone.add(n)
                spare.append(n)
                changed = True
                break
        return spare

    def apply(self, change: Change) -> None:
        """Put a change in the draft. A switch back to how the base has it is dropped, so
        turning something on and off again leaves no change."""
        base = set(self.base())
        for name in change.on:
            self._set(name, True, base)
        for name in change.off:
            self._set(name, False, base)
            self.draft.reasons.pop(name, None)
        template = set(self.template_modules(self.template))
        for name, why in change.why:
            if name in template and name not in self.reasons:
                self.draft.reasons.pop(name, None)  # a template module is asked for
            else:
                self.draft.reasons[name] = why

    def _set(self, name: str, on: bool, base: set[str]) -> None:
        if (name in base) == on:
            self.draft.modules.pop(name, None)
        else:
            self.draft.modules[name] = on

    def _starting(self, template: str) -> list[str]:
        """TP5: a new Themi has only the website's chat, which nobody is asked to give up
        for a template whose own chat isn't set up yet."""
        names = list(self.template_modules(template))
        if self.config.template == "empty" and WEB_CHAT in self.desired():
            names += [WEB_CHAT] if WEB_CHAT not in names else []
        return names

    def switch_template(self, template: str, private: bool = False) -> TemplateSwitch:
        """What changing to `template` would do (nothing is changed). `private`: and
        turning Private on with it."""
        now = self.desired()
        whole = self._starting(template)
        private = private or self.private
        after = [n for n in whole if not (private and self.contacts(n))]
        gone = [n for n in now if n not in after]
        # each module that goes on its own account, with what goes because it needs it
        roots = [n for n in gone if not any(g in self.needs(n) for g in gone)]
        off = tuple((n, tuple(self.needed_by(n, gone))) for n in roots)
        return TemplateSwitch(
            template,
            off,
            tuple(n for n in after if n not in now),
            tuple(n for n in whole if n not in after),
            private,
        )

    def use_template(self, template: str) -> None:
        """Put the switch in the draft: the new template whole, the switches gone."""
        gains_chat = WEB_CHAT in set(self._starting(template)) - set(
            self.template_modules(template)
        )
        self.draft.template = None if template == self.config.template else template
        self.draft.modules.clear()
        if self.draft.template and gains_chat:
            self.draft.modules[WEB_CHAT] = True

    # ----- MP5: who can use what ---------------------------------------------------------

    def roles(self) -> dict[str, tuple[str, ...]]:
        """Each role's module list as it will be: the template's, themi.toml's, the draft's."""
        out = dict(self.template_roles(self.template))
        if not self.draft.template:
            out.update(self.config.roles)
        out.update({role: tuple(modules) for role, modules in self.draft.roles.items()})
        return out

    def may_use(self, role: str, name: str) -> bool:
        modules = self.roles().get(role, ("*",))
        if "*" in modules:
            return f"-{name}" not in modules
        return name in modules

    def let_use(self, role: str, name: str, allowed: bool) -> None:
        """Let `role` use `name`, or not, in the draft."""
        if self.may_use(role, name) == allowed:
            return
        modules = [m for m in self.roles().get(role, ("*",)) if m not in (name, f"-{name}")]
        if "*" in modules and not allowed:
            modules.append(f"-{name}")
        elif "*" not in modules and allowed:
            modules.append(name)
        settled = dict(self.template_roles(self.template))
        if not self.draft.template:
            settled.update(self.config.roles)
        if tuple(modules) == settled.get(role, ("*",)):
            self.draft.roles.pop(role, None)
        else:
            self.draft.roles[role] = modules

    # ----- the result -------------------------------------------------------------------

    def as_config(self) -> InstanceConfig:
        """The config this draft makes (its secrets are applied separately, in SP6)."""
        template = list(self.template_modules(self.template))
        chosen = self.chosen()
        core = dict(self.config.core)
        if self.draft.private is not None:
            core.pop("private", None)
            if self.draft.private:
                core["private"] = True
        sections = {name: dict(values) for name, values in self.config.sections.items()}
        for name, values in self.draft.sections.items():
            merged = sections.setdefault(name, {})
            for key, value in values.items():
                if value is None or value == "":
                    merged.pop(key, None)
                else:
                    merged[key] = value
        added = [n for n in chosen if n not in template]
        removed = [n for n in template if n not in chosen]
        # IN9c: one split from another is named when it isn't on or off with it
        read = with_split([n for n in (*template, *added) if n not in removed], self.known,
                          (*added, *removed), removed)  # fmt: skip
        added += [n for n in chosen if n not in read]
        removed += [n for n in read if n not in chosen]
        return replace(
            self.config,
            template=self.template,
            added=tuple(added),
            removed=tuple(removed),
            sections={n: v for n, v in sections.items() if v},
            roles=self._changed_roles(),
            core=core,
        )

    def _changed_roles(self) -> dict[str, tuple[str, ...]]:
        """MP5: the roles whose lists differ from the template's, for themi.toml."""
        template = self.template_roles(self.template)
        return {
            role: modules
            for role, modules in self.roles().items()
            if modules != template.get(role, ("*",))
        }
