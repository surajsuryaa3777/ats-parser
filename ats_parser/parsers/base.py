"""Parser backend protocol and registry.

Example:
    >>> from ats_parser.parsers.base import available_backends
    >>> "heuristic" in available_backends()
    True
"""

from __future__ import annotations

import abc
import logging
from collections.abc import Callable

from ats_parser.ingest.base import IngestedDoc
from ats_parser.schema import ParseResult

log = logging.getLogger(__name__)


class ParserBackend(abc.ABC):
    """A resume parser that turns an :class:`IngestedDoc` into a :class:`ParseResult`."""

    name: str = "base"

    @abc.abstractmethod
    def parse(self, doc: IngestedDoc, resume_id: str) -> ParseResult:
        """Parse one document. Example: ``backend.parse(doc, "r001").backend``."""

    def is_available(self) -> bool:
        """Whether runtime dependencies / credentials are present."""
        return True


_REGISTRY: dict[str, Callable[[], ParserBackend]] = {}


def register(name: str) -> Callable[[Callable[[], ParserBackend]], Callable[[], ParserBackend]]:
    """Decorator registering a backend factory under ``name``.

    Example: ``@register("mine")\\nclass Mine(ParserBackend): ...``.
    """

    def deco(factory: Callable[[], ParserBackend]) -> Callable[[], ParserBackend]:
        _REGISTRY[name] = factory
        return factory

    return deco


def _ensure_loaded() -> None:
    # Import modules for their registration side effects.
    from ats_parser.parsers import commercial, heuristic, pyresparser_backend, tika_backend  # noqa: F401


def available_backends() -> list[str]:
    """Sorted names of all registered backends. Example: ``available_backends()[0]``."""
    _ensure_loaded()
    return sorted(_REGISTRY)


def get_backend(name: str) -> ParserBackend:
    """Instantiate a backend by name. Example: ``get_backend("heuristic").name``."""
    _ensure_loaded()
    if name not in _REGISTRY:
        raise KeyError(f"unknown backend {name!r}; known: {sorted(_REGISTRY)}")
    return _REGISTRY[name]()


def enabled_backends() -> list[str]:
    """Backends enabled by feature flags and actually available at runtime.

    Example: ``enabled_backends() == ["heuristic"]`` with default settings.
    """
    from ats_parser.config import get_settings

    s = get_settings()
    flags = {
        "heuristic": s.enable_heuristic,
        "pyresparser": s.enable_pyresparser,
        "tika": s.enable_tika,
        "textkernel": s.enable_textkernel,
        "daxtra": s.enable_daxtra,
        "rchilli": s.enable_rchilli,
    }
    out = []
    for name in available_backends():
        if flags.get(name, False) and get_backend(name).is_available():
            out.append(name)
    return out
