"""ST1: the Settings page's rows, made from the loaded modules' models.

Every `setting` of every loaded module is on the page: each person's under Mine, the
household's under Household. A model has a row under its module's group's heading
(`ModuleGroup.settings_heading`), which groups with little to set share; a field that names
another row goes there while that row is on the page. The core's own rows (quiet hours,
phrasing) come first, under "You and Themi", and modules' fields can join those too.

The form says which settings it showed (`SHOWN`), and only those are saved. A page left
open since before an update doesn't have a setting the update added, and a checkbox it
didn't have must not be read as unticked.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from themi.accounts import Member
from themi.accounts.household import HouseholdSettings
from themi.accounts.preferences import Preferences
from themi.accounts.setting import PageHeading, SettingsModel, extra_of
from themi.modules.base import Module
from themi.modules.groups import OWN_TINT, YOU_HEADING, group_of, icon_of
from themi.web import model_forms

SHOWN = "shown"  # the form's field naming the settings it has, as "model.field" words
YOU = YOU_HEADING


@dataclass(frozen=True)
class CoreRow:
    """One of the core's own rows: `template` is its body, `said` what's set now."""

    id: str
    title: str
    template: str
    order: int
    said: Callable[[Mapping[str, Any]], str]  # given the page's values
    icon: str  # MP9: on Themi's own colour, even when a module's setting joins the row


@dataclass
class Row:
    id: str
    title: str
    heading: PageHeading
    order: int
    icon: str  # MP9: the module's whose row it is, in its group's colour
    tint: str
    meta: str = ""
    intro: str = ""
    template: str = ""  # a core row's body, before the modules' inputs
    inputs: list[model_forms.Input] = field(default_factory=list)
    sections: list[str] = field(default_factory=list)  # the modules' own templates
    modules: list[tuple[str, str]] = field(default_factory=list)  # (name, title)
    open: bool = False


@dataclass(frozen=True)
class RowGroup:
    heading: PageHeading
    rows: list[Row]


@dataclass(frozen=True)
class SettingsPart:
    """ST4: a few settings shown on a page of their module's, saved where Settings saves."""

    inputs: list[model_forms.Input]
    shown: str
    action: str


def own_row(cls: type[Module] | Module, model: type[SettingsModel]) -> str:
    return model.row or cls.name


def row_title(cls: type[Module] | Module, model: type[SettingsModel]) -> str:
    return model.row_title or cls.title or cls.name


def heading_of(cls: type[Module], model: type[SettingsModel] | None) -> PageHeading:
    own = model.row_heading if model is not None else None
    return own or group_of(cls).settings_heading


def places(
    cls: type[Module] | Module, model: type[SettingsModel], rows: Iterable[str]
) -> dict[str, str]:
    """The row each of a model's fields is on, given the rows the page has."""
    have = set(rows)
    out = {}
    for name, info in model.model_fields.items():
        wanted = str(extra_of(info).get("row", ""))
        out[name] = wanted if wanted in have else own_row(cls, model)
    return out


def offered(model: type[SettingsModel], services: Any, member: Member | None) -> set[str]:
    """The model's fields this member is offered."""
    every = set(model.model_fields)
    if member is None or not issubclass(model, Preferences):
        return every
    shown = model.on_form(services, member)
    return every if shown is None else shown


class SettingsPage:
    """One tab: the loaded modules' models of one kind, with their values and the rows
    they make."""

    def __init__(
        self,
        app: Any,
        kind: type[Preferences] | type[HouseholdSettings],
        member: Member,
        core: Sequence[CoreRow] = (),
    ) -> None:
        self.app = app
        self.member = member
        self.core = core
        self.personal = issubclass(kind, Preferences)
        self.models: list[tuple[Module, type[Any], set[str]]] = []
        for module in app.modules:
            model = module.preferences if self.personal else module.household
            if model is None:
                continue
            fields = offered(model, app.services, member)
            if fields:
                self.models.append((module, model, fields))
        # whose each row is: a row more than one module is on is the first's that calls it its own
        self.owners: dict[str, tuple[Module, type[Any]]] = {}
        for module, model, _ in self.models:
            self.owners.setdefault(own_row(module, model), (module, model))
        self.row_ids = [*(c.id for c in core), *self.owners]

    def current(self, model: type[Any]) -> Any:
        if self.personal:
            return self.app.store.preferences(self.member.id, model)
        return self.app.store.household(model)

    def sections(self) -> list[tuple[Module, Any]]:
        """The modules' settings a model can't describe: each person's only."""
        if not self.personal:
            return []
        services = self.app.services
        return [(m, s) for m in self.app.modules for s in services.owned_by(m.name).settings]

    def _name(self, model: type[Any], name: str) -> str:
        """A setting's name in the form. The household's carry their module's, since the
        children's stages share names (`contacts`, `allergies`)."""
        return name if self.personal else f"{model.module}.{name}"

    def _own(self, model: type[Any], form: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
        """A form's values for one model, by the model's own names."""
        if form is None:
            return None
        names = {n: self._name(model, n) for n in model.model_fields}
        return {n: form[key] for n, key in names.items() if key in form}

    # ----- showing ------------------------------------------------------------------------

    def groups(
        self,
        values: dict[str, Any],
        opened: str = "",
        typed: Mapping[str, Any] | None = None,
    ) -> list[RowGroup]:
        """The rows under their groups. `values`: what the core's templates show; the
        modules' sections add theirs. `typed`: a form that wasn't saved."""
        rows: dict[str, Row] = {}
        for c in self.core:
            rows[c.id] = Row(
                c.id, c.title, YOU, c.order, c.icon, OWN_TINT, c.said(values), template=c.template
            )
        for module, model, fields in self.models:
            now = self.current(model)
            before = {i.name: i.value for i in model_forms.inputs(model, now, fields)}
            where = places(module, model, self.row_ids)
            for item in model_forms.inputs(model, now, fields, self._own(model, typed)):
                row_id = where[item.name]
                row = rows.get(row_id)
                if row is None:
                    owner, owners_model = self.owners[row_id]
                    row = rows[row_id] = self._row(owner, owners_model)
                    said = now if owners_model is model else self.current(owners_model)
                    row.meta = said.said() or _first_said(item)
                row.inputs.append(replace(item, name=self._name(model, item.name)))
                self._from(row, module)
                if item.kind != "elsewhere" and item.value != before[item.name]:
                    row.open = True  # what they typed, still to save
        for module, section in self.sections():
            extra = section.values(self.member) if section.values else {}
            if extra and not any(extra.values()):
                continue  # nothing to show for this person
            values.update(extra)
            model = module.preferences
            row_id = own_row(module, model) if model else module.name
            row = rows.get(row_id)
            if row is None:
                row = rows[row_id] = self._row(module, model or Preferences)
            row.sections.append(section.template)
            self._from(row, module)
        if opened in rows:
            rows[opened].open = True
        under: dict[PageHeading, RowGroup] = {}
        for row in sorted(rows.values(), key=lambda r: (r.heading.order, r.order, r.title)):
            under.setdefault(row.heading, RowGroup(row.heading, [])).rows.append(row)
        return list(under.values())

    @staticmethod
    def _row(module: Module, model: type[SettingsModel]) -> Row:
        return Row(
            own_row(module, model),
            row_title(module, model),
            heading_of(type(module), model),
            model.row_order,
            icon_of(type(module)),
            group_of(type(module)).tint,
            intro=model.row_intro,
        )

    @staticmethod
    def _from(row: Row, module: Module) -> None:
        if (entry := (module.name, module.title or module.name)) not in row.modules:
            row.modules.append(entry)

    def shown(self) -> str:
        """What goes in the form's `SHOWN` field."""
        return " ".join(
            f"{model.module}.{name}" for _, model, fields in self.models for name in sorted(fields)
        )

    def part(self, module: str, names: Sequence[str]) -> SettingsPart | None:
        """ST4: some of one module's settings, to change on its own page; None when they
        aren't this member's to see."""
        for loaded, model, fields in self.models:
            if loaded.name == module and (wanted := [n for n in names if n in fields]):
                now = {i.name: i for i in model_forms.inputs(model, self.current(model), fields)}
                return SettingsPart(
                    [replace(now[n], name=self._name(model, n)) for n in wanted],
                    " ".join(f"{model.module}.{n}" for n in wanted),
                    "/settings" if self.personal else "/settings/household",
                )
        return None

    # ----- saving -------------------------------------------------------------------------

    def save(self, form: Mapping[str, Any]) -> None:
        """Save what the form showed. Raises InvalidValue for the first that won't do; the
        caller's transaction then leaves everything as it was."""
        listed = form.get(SHOWN)
        had = set(str(listed).split()) if listed is not None else None
        store = self.app.store
        for _, model, fields in self.models:
            shown = {n for n in fields if had is None or f"{model.module}.{n}" in had}
            values = model_forms.parse(model, self._own(model, form) or {}, shown)
            if not values:
                continue
            if self.personal:
                store.save_preferences(self.member, self.member.id, model, **values)
            else:
                store.save_household(self.member, model, **values)
        for _, section in self.sections():
            if section.save is not None:
                section.save(self.member, form)


def _first_said(item: model_forms.Input) -> str:
    return f"{item.label}: {item.said or 'none yet'}"


def linked_rows(
    cls: type[Module],
    model: type[SettingsModel] | None,
    modules: Iterable[Module],
    core: Sequence[CoreRow] = (),
) -> list[tuple[str, str]]:
    """The Settings rows a module's settings are on, as (id, title), for its own page."""
    if model is None:
        return []
    personal = issubclass(model, Preferences)
    titles = {c.id: c.title for c in core}
    for other in modules:
        theirs = other.preferences if personal else other.household
        if theirs is not None:
            titles[own_row(other, theirs)] = row_title(other, theirs)
    titles.setdefault(own_row(cls, model), row_title(cls, model))
    found = dict.fromkeys(places(cls, model, titles).values())
    return [(row, titles[row]) for row in found]
