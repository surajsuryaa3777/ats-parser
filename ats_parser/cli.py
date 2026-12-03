"""Command-line interface (``ats-parser --help``).

Every command exits non-zero on failure and prints machine-readable JSON with ``--json``.

Example:
    $ ats-parser version --json
    {"version": "0.1.0"}
"""

from __future__ import annotations

import json
import logging
from typing import Any

import typer

from ats_parser import __version__

app = typer.Typer(
    name="ats-parser",
    help="Resume parser & ATS compatibility engine (verified field-level compatibility).",
    no_args_is_help=True,
)
log = logging.getLogger("ats_parser")


def emit(payload: Any, as_json: bool) -> None:
    """Write a payload to stdout as canonical JSON or readable text.

    Example: ``emit({"ok": True}, as_json=True)`` prints ``{"ok": true}``.
    """
    if as_json:
        typer.echo(json.dumps(payload, sort_keys=True, ensure_ascii=False))
    else:
        typer.echo(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))


@app.callback()
def main(verbose: bool = typer.Option(False, "--verbose", "-v", help="Debug logging.")) -> None:
    """Configure logging for all commands."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )


@app.command()
def version(as_json: bool = typer.Option(False, "--json", help="Emit JSON.")) -> None:
    """Print the package version. Example: ``ats-parser version --json``."""
    emit({"version": __version__}, as_json)
