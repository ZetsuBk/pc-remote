"""Action registry: plugins register actions and status providers here.

A plugin is a .py file in the plugins folder with a ``register(remote)``
function. ``remote`` is a :class:`Registry`.
"""
from __future__ import annotations

import importlib.util
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("pcremote.registry")

PARAM_TYPES = ("number", "time", "text", "choice")
TEXT_MAX = 200
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_MISSING = object()


class UnknownAction(KeyError):
    """No action with that id."""


class ParamError(ValueError):
    """A parameter is missing or invalid."""


@dataclass
class Param:
    name: str
    label: str
    type: str = "number"
    default: Any = None
    min: float | None = None
    max: float | None = None
    choices: list[str] | None = None
    presets: list | None = None
    unit: str | None = None

    def __post_init__(self) -> None:
        if self.type not in PARAM_TYPES:
            raise ValueError(f"Unknown param type {self.type!r}")

    def coerce(self, value: Any) -> Any:
        if value is None or value == "":
            if self.default is not None:
                return self.default
            raise ParamError(f"{self.label} is required.")
        return getattr(self, f"_coerce_{self.type}")(value)

    def _coerce_number(self, value: Any) -> int | float:
        if isinstance(value, bool):
            raise ParamError(f"{self.label} must be a number.")
        try:
            num = float(value)
        except (TypeError, ValueError):
            raise ParamError(f"{self.label} must be a number.") from None
        if num != num or num in (float("inf"), float("-inf")):
            raise ParamError(f"{self.label} must be a number.")
        if self.min is not None and num < self.min:
            raise ParamError(f"{self.label} must be at least {self.min:g}.")
        if self.max is not None and num > self.max:
            raise ParamError(f"{self.label} must be at most {self.max:g}.")
        return int(num) if num.is_integer() else num

    def _coerce_time(self, value: Any) -> str:
        if not isinstance(value, str) or not _TIME_RE.match(value.strip()):
            raise ParamError(f"{self.label} must be a time like 23:30.")
        return value.strip()

    def _coerce_text(self, value: Any) -> str:
        text = str(value)
        if len(text) > TEXT_MAX:
            raise ParamError(f"{self.label} is too long (max {TEXT_MAX} characters).")
        return text

    def _coerce_choice(self, value: Any) -> str:
        if value not in (self.choices or []):
            raise ParamError(f"{self.label} must be one of: {', '.join(self.choices or [])}.")
        return value


@dataclass
class Action:
    id: str
    label: str
    handler: Callable[..., str]
    group: str = "General"
    params: list[Param] = field(default_factory=list)
    confirm: str | None = None
    danger: bool = False
    icon: str | None = None
    listed: bool = True

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "group": self.group,
            "params": [asdict(p) for p in self.params],
            "confirm": self.confirm,
            "danger": self.danger,
            "icon": self.icon,
            "listed": self.listed,
        }


@dataclass
class ImageView:
    id: str
    label: str
    handler: Callable[..., tuple[bytes, str]]
    group: str = "General"
    params: list[Param] = field(default_factory=list)
    refresh: float = 1.0
    icon: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "group": self.group,
            "params": [asdict(p) for p in self.params],
            "refresh": self.refresh,
            "icon": self.icon,
        }


def _coerce_all(params: list[Param], values: dict) -> dict:
    values = values or {}
    return {p.name: p.coerce(values.get(p.name)) for p in params}


class Registry:
    def __init__(self) -> None:
        self._actions: dict[str, Action] = {}
        self._images: dict[str, ImageView] = {}
        self._status: list[Callable[[], list[dict]]] = []

    def _check_new_id(self, id: str) -> None:
        if id in self._actions or id in self._images:
            raise ValueError(f"{id!r} is already registered")

    def action(self, id: str, label: str, group: str = "General", params=(),
               confirm: str | None = None, danger: bool = False, icon: str | None = None,
               listed: bool = True):
        """Decorator: register ``handler(**params) -> str`` as an action.

        ``icon`` names one of the page's built-in icons (power, restart, clock,
        monitor, lock, x, bolt). ``listed=False`` keeps the action off the page;
        it can still be offered by a status item (see ``status``).
        """
        self._check_new_id(id)

        def decorator(handler: Callable[..., str]) -> Callable[..., str]:
            self._actions[id] = Action(id, label, handler, group, list(params), confirm, danger, icon, listed)
            return handler

        return decorator

    def image(self, id: str, label: str, group: str = "General", params=(), refresh: float = 1.0,
              icon: str | None = None):
        """Decorator: register ``handler(**params) -> (bytes, "image/...")`` as a picture
        the page shows and refreshes every ``refresh`` seconds while it is open."""
        self._check_new_id(id)

        def decorator(handler: Callable[..., tuple[bytes, str]]) -> Callable[..., tuple[bytes, str]]:
            self._images[id] = ImageView(id, label, handler, group, list(params), refresh, icon)
            return handler

        return decorator

    def status(self, func: Callable[[], list[dict]]) -> Callable[[], list[dict]]:
        """Decorator: register a provider returning ``[{"label", "value"}, ...]``.

        Optional keys: ``"active": False`` hides the item; ``"active": True``
        highlights it; ``"action": {"id": ..., "label": ...}`` adds a button.
        """
        self._status.append(func)
        return func

    def list_actions(self) -> list[dict]:
        return [a.to_dict() for a in self._actions.values()]

    def list_images(self) -> list[dict]:
        return [i.to_dict() for i in self._images.values()]

    def run(self, action_id: str, params: dict) -> str:
        action = self._actions.get(action_id)
        if action is None:
            raise UnknownAction(action_id)
        return action.handler(**_coerce_all(action.params, params))

    def render(self, image_id: str, params: dict) -> tuple[bytes, str]:
        view = self._images.get(image_id)
        if view is None:
            raise UnknownAction(image_id)
        result = view.handler(**_coerce_all(view.params, params))
        if (not isinstance(result, tuple) or len(result) != 2 or not isinstance(result[0], (bytes, bytearray))
                or not isinstance(result[1], str) or not result[1].startswith("image/")):
            raise TypeError(f"Image {image_id!r} must return (bytes, 'image/...')")
        return bytes(result[0]), result[1]

    def statuses(self) -> list[dict]:
        items: list[dict] = []
        for provider in self._status:
            try:
                items.extend(provider() or [])
            except Exception:
                log.exception("Status provider %s failed", getattr(provider, "__name__", provider))
        return items

    def load_plugins(self, directory: Path) -> list[str]:
        """Load every ``*.py`` in ``directory`` not starting with ``_``."""
        loaded: list[str] = []
        for path in sorted(Path(directory).glob("*.py")):
            if path.name.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(f"pcremote_plugin_{path.stem}", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                register = getattr(module, "register", None)
                if not callable(register):
                    raise TypeError("plugin has no register(remote) function")
                register(self)
            except Exception:
                log.exception("Could not load plugin %s", path.name)
                continue
            loaded.append(path.stem)
            log.info("Loaded plugin %s", path.stem)
        return loaded
