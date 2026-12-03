"""Commercial parser adapters (Textkernel, Daxtra, RChilli): stubs behind feature flags.

They read an API key from the environment and are no-ops when it is unset. No network
calls are implemented yet: wiring a vendor needs a contract and key from the user.

Example:
    >>> from ats_parser.parsers.commercial import TextkernelBackend
    >>> TextkernelBackend().is_available()  # no TEXTKERNEL_API_KEY in env
    False
"""

from __future__ import annotations

import logging

from ats_parser.config import get_settings
from ats_parser.ingest.base import IngestedDoc
from ats_parser.parsers.base import ParserBackend, register
from ats_parser.schema import ParseResult, Resume

log = logging.getLogger(__name__)


class _CommercialStub(ParserBackend):
    env_attr = ""

    def _key(self) -> str | None:
        secret = getattr(get_settings(), self.env_attr)
        return secret.get_secret_value() if secret is not None else None

    def is_available(self) -> bool:
        """True only when the vendor API key is set."""
        return bool(self._key())

    def parse(self, doc: IngestedDoc, resume_id: str) -> ParseResult:
        """No-op: returns an empty result with a warning (adapter not implemented).

        Example: ``TextkernelBackend().parse(doc, "r1").warnings[0]``.
        """
        msg = (
            f"{self.name}: API key not set; backend disabled"
            if not self._key()
            else f"{self.name}: adapter stub, no request sent"
        )
        log.info(msg)
        return ParseResult(
            resume_id=resume_id,
            backend=self.name,
            extracted=Resume(),
            raw_text=doc.text,
            warnings=[msg],
        )


@register("textkernel")
class TextkernelBackend(_CommercialStub):
    """Textkernel Tx adapter stub (``TEXTKERNEL_API_KEY``)."""

    name = "textkernel"
    env_attr = "textkernel_api_key"


@register("daxtra")
class DaxtraBackend(_CommercialStub):
    """Daxtra adapter stub (``DAXTRA_API_KEY``)."""

    name = "daxtra"
    env_attr = "daxtra_api_key"


@register("rchilli")
class RChilliBackend(_CommercialStub):
    """RChilli adapter stub (``RCHILLI_API_KEY``)."""

    name = "rchilli"
    env_attr = "rchilli_api_key"
