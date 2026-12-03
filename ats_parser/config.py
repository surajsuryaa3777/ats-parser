"""Runtime configuration via pydantic-settings (env vars prefixed ``ATS_`` or ``.env``).

Example:
    >>> from ats_parser.config import get_settings
    >>> get_settings().database_url.startswith("sqlite")
    True
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent
DATA_DIR = REPO_ROOT / "data"


class Settings(BaseSettings):
    """All runtime settings. Secrets are only ever read from the environment."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="ATS_", extra="ignore")

    data_dir: Path = DATA_DIR
    database_url: str = "sqlite:///./ats_parser.db"
    encryption_key: SecretStr | None = Field(
        default=None, description="Fernet key for PII at rest; generated per-process if unset."
    )
    api_key: SecretStr | None = Field(default=None, validation_alias="API_KEY")
    log_pii: bool = False
    soffice_bin: str = "soffice"

    # Parser backends (feature flags)
    enable_heuristic: bool = True
    enable_pyresparser: bool = False
    enable_tika: bool = False
    enable_textkernel: bool = False
    enable_daxtra: bool = False
    enable_rchilli: bool = False

    # pyresparser runs out-of-process (Python 3.9 + spaCy 2); see scripts/setup_pyresparser.sh
    pyresparser_python: Path | None = REPO_ROOT / ".venv-pyresparser" / "bin" / "python"
    pyresparser_timeout_s: int = 600
    # Apache Tika (tika-python); a local server jar avoids a runtime download
    tika_server_jar: str | None = str(REPO_ROOT / ".tika" / "tika-server.jar")

    # Commercial adapters: no-op when unset
    textkernel_api_key: SecretStr | None = Field(
        default=None, validation_alias="TEXTKERNEL_API_KEY"
    )
    daxtra_api_key: SecretStr | None = Field(default=None, validation_alias="DAXTRA_API_KEY")
    rchilli_api_key: SecretStr | None = Field(default=None, validation_alias="RCHILLI_API_KEY")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings. Example: ``get_settings().enable_heuristic`` -> ``True``."""
    return Settings()
