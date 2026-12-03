"""Encrypted resume store (SQLAlchemy; SQLite by default, Postgres via ``ATS_DATABASE_URL``).

PII never touches the database in clear text: each record is a Fernet-encrypted JSON blob
keyed by a random id. Records can be deleted. Nothing is used for training.

Example:
    >>> from ats_parser.storage.store import ResumeStore
    >>> s = ResumeStore("sqlite://", key=ResumeStore.new_key())
    >>> rid = s.put({"name": "Jane"})
    >>> s.get(rid)
    {'name': 'Jane'}
    >>> s.delete(rid), s.get(rid)
    (True, None)
"""

from __future__ import annotations

import json
import logging
import secrets
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import LargeBinary, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool

log = logging.getLogger(__name__)


class _Base(DeclarativeBase):
    pass


class StoredResume(_Base):
    """One encrypted record. Only the opaque id is stored in clear."""

    __tablename__ = "resumes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class ResumeStore:
    """Encrypted key-value store for parse results."""

    def __init__(self, url: str, key: bytes) -> None:
        if url.startswith("sqlite"):
            extra: dict[str, Any] = {"connect_args": {"check_same_thread": False}}
            if url in ("sqlite://", "sqlite:///:memory:"):
                extra["poolclass"] = StaticPool
            self._engine = create_engine(url, **extra)
        else:
            self._engine = create_engine(url)
        _Base.metadata.create_all(self._engine)
        self._fernet = Fernet(key)

    @staticmethod
    def new_key() -> bytes:
        """Generate a Fernet key. Example: ``len(ResumeStore.new_key()) == 44``."""
        return Fernet.generate_key()

    def put(self, payload: dict[str, Any]) -> str:
        """Encrypt and store; returns the new id. Example: ``store.put({"a": 1})``."""
        rid = secrets.token_hex(16)
        blob = self._fernet.encrypt(json.dumps(payload, sort_keys=True).encode())
        with Session(self._engine) as s, s.begin():
            s.add(StoredResume(id=rid, ciphertext=blob))
        return rid

    def get(self, rid: str) -> dict[str, Any] | None:
        """Decrypt a record, or ``None`` if absent. Example: ``store.get("missing") is None``."""
        with Session(self._engine) as s:
            row = s.get(StoredResume, rid)
            if row is None:
                return None
            try:
                data: dict[str, Any] = json.loads(self._fernet.decrypt(row.ciphertext))
            except InvalidToken:
                log.error("record %s cannot be decrypted with the current key", rid)
                return None
            return data

    def delete(self, rid: str) -> bool:
        """Delete a record permanently. Example: ``store.delete(rid)`` -> ``True``."""
        with Session(self._engine) as s, s.begin():
            row = s.get(StoredResume, rid)
            if row is None:
                return False
            s.delete(row)
        return True

    def ids(self) -> list[str]:
        """All record ids, sorted. Example: ``store.ids()``."""
        with Session(self._engine) as s:
            return sorted(s.scalars(select(StoredResume.id)))
