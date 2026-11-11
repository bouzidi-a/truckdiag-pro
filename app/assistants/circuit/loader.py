"""Load and validate circuit templates (stage 10).

Shipped templates live in ``app/assistants/circuit/templates/*.yaml``; the user's own copies live in the data
folder under ``circuit_templates/``. A user template with the same ``key`` overrides the shipped one (copy, edit
the copy; shipped files are never edited in place). YAML is loaded with the safe loader — templates are data,
never code. Mirrors ``app/profiles/loader.py`` so both behave the same way.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.assistants.circuit.schema import CircuitTemplate

log = logging.getLogger(__name__)

SHIPPED_DIR = Path(__file__).resolve().parent / "templates"
USER_SUBDIR = "circuit_templates"


class TemplateError(ValueError):
    """A circuit template file is invalid; the message names the file and the problem."""


@dataclass(frozen=True)
class LoadedTemplate:
    template: CircuitTemplate
    path: Path
    is_user: bool


def load_template_file(path: Path) -> CircuitTemplate:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TemplateError(f"{path.name}: cannot read the file — {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise TemplateError(f"{path.name}: not valid YAML — {exc}") from exc
    if not isinstance(data, dict):
        raise TemplateError(f"{path.name}: the top level must be a mapping")
    try:
        return CircuitTemplate.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = " → ".join(str(p) for p in first["loc"]) or "(root)"
        raise TemplateError(f"{path.name}: {location}: {first['msg']}") from exc


def shipped_dir() -> Path:
    return SHIPPED_DIR


def user_dir(data_dir: Path) -> Path:
    path = data_dir / USER_SUBDIR
    path.mkdir(parents=True, exist_ok=True)
    return path


class CircuitTemplateLibrary:
    """All circuit templates the app knows: shipped, then user copies (a user key overrides the shipped one)."""

    def __init__(self, data_dir: Path | None = None, shipped: Path | None = None) -> None:
        self._data_dir = data_dir
        self._shipped = shipped or shipped_dir()
        self._templates: dict[str, LoadedTemplate] = {}
        self.errors: list[str] = []
        self.reload()

    def reload(self) -> None:
        self._templates = {}
        self.errors = []
        for path in sorted(self._shipped.glob("*.yaml")):
            self._add(path, is_user=False)
        if self._data_dir is not None:
            for path in sorted(user_dir(self._data_dir).glob("*.yaml")):
                self._add(path, is_user=True)  # user templates added last → override shipped

    def _add(self, path: Path, is_user: bool) -> None:
        try:
            template = load_template_file(path)
        except TemplateError as exc:
            self.errors.append(str(exc))
            log.warning("Skipping circuit template %s: %s", path.name, exc)
            return
        self._templates[template.key] = LoadedTemplate(template, path, is_user)

    def all(self) -> list[LoadedTemplate]:
        return sorted(self._templates.values(),
                      key=lambda t: (t.template.category.value, t.template.component_en))

    def get(self, key: str) -> LoadedTemplate | None:
        return self._templates.get(key)

    def for_spn(self, spn: int) -> list[LoadedTemplate]:
        """Templates whose related SPN(s) match — used by the fault detail "test this circuit" action."""
        return [t for t in self.all()
                if t.template.related_spn == spn or spn in t.template.related_spns]

    @property
    def keys(self) -> list[str]:
        return sorted(self._templates)
