"""Klucz API (#348, ADR-066): format, skrót, zakresy i limity — czysta logika bez bazy i frameworka.

Klucz ma postać ``dzk_<key_id>_<sekret>``: ``key_id`` (12 znaków ``[a-z0-9]``) to publiczny identyfikator do wyszukania
wiersza i do logów, ``sekret`` to 32 losowe bajty (base64url, 43 znaki). Pełny klucz pokazuje się raz — przy wydaniu;
w bazie jest wyłącznie SHA-256 całego klucza. Skrót bez soli jest tu wystarczający, bo klucz ma 256 bitów losowości
(atak słownikowy nie ma czego zgadywać), a wyszukiwanie po ``key_id`` nie wymaga porównywania skrótów wielu wierszy.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from typing import Final

KEY_PREFIX: Final[str] = "dzk"
_ID_ALPHABET: Final[str] = "abcdefghijklmnopqrstuvwxyz0123456789"
_KEY_PATTERN: Final[re.Pattern[str]] = re.compile(r"^dzk_([a-z0-9]{12})_([A-Za-z0-9_-]{43})$")

SCOPE_ANALYSES_READ: Final[str] = "analyses:read"
SCOPE_ANALYSES_WRITE: Final[str] = "analyses:write"
SCOPE_BATCHES_READ: Final[str] = "batches:read"
SCOPE_BATCHES_WRITE: Final[str] = "batches:write"
ALL_SCOPES: Final[tuple[str, ...]] = (
    SCOPE_ANALYSES_READ,
    SCOPE_ANALYSES_WRITE,
    SCOPE_BATCHES_READ,
    SCOPE_BATCHES_WRITE,
)
DEFAULT_SCOPES: Final[tuple[str, ...]] = (SCOPE_ANALYSES_READ, SCOPE_ANALYSES_WRITE)

# Skrót do porównania, gdy ``key_id`` nie istnieje: czas odpowiedzi nie zdradza, czy identyfikator jest znany.
_DUMMY_HASH: Final[str] = hashlib.sha256(b"dzk-no-such-key").hexdigest()


@dataclass(frozen=True)
class KeyLimits:
    """Limity klucza; wszystkie dodatnie (``daily_quota`` może być 0 = klucz tylko do odczytu)."""

    rate_limit_per_minute: int
    daily_quota: int
    max_active_jobs: int
    max_batch_items: int

    def validate(self) -> None:
        if self.rate_limit_per_minute < 1 or self.max_active_jobs < 1 or self.max_batch_items < 1 or self.daily_quota < 0:
            raise ValueError("Limity klucza muszą być dodatnie (dobowy budżet może być równy 0).")


@dataclass(frozen=True)
class ApiPrincipal:
    """Uwierzytelniony klucz: tożsamość i jego limity (bez sekretu)."""

    id: str
    key_id: str
    name: str
    scopes: frozenset[str]
    limits: KeyLimits

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes


@dataclass(frozen=True)
class GeneratedKey:
    key_id: str
    secret_key: str
    key_hash: str


def validate_scopes(scopes: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """Zakresy bez powtórzeń i tylko znane; pusta lista jest błędem (klucz bez uprawnień nie ma sensu)."""
    unknown = sorted(set(scopes) - set(ALL_SCOPES))
    if unknown:
        raise ValueError("Nieznane zakresy klucza: " + ", ".join(unknown) + ".")
    unique = tuple(scope for scope in ALL_SCOPES if scope in set(scopes))
    if not unique:
        raise ValueError("Klucz musi mieć co najmniej jeden zakres.")
    return unique


def hash_key(secret_key: str) -> str:
    return hashlib.sha256(secret_key.encode("utf-8")).hexdigest()


def generate_key() -> GeneratedKey:
    key_id = "".join(secrets.choice(_ID_ALPHABET) for _ in range(12))
    secret_key = f"{KEY_PREFIX}_{key_id}_{secrets.token_urlsafe(32)}"
    return GeneratedKey(key_id=key_id, secret_key=secret_key, key_hash=hash_key(secret_key))


def parse_key_id(presented: str | None) -> str | None:
    """``key_id`` z przedstawionego klucza albo ``None``, gdy format jest błędny (bez zdradzania, co dokładnie)."""
    if not presented:
        return None
    match = _KEY_PATTERN.fullmatch(presented.strip())
    return match.group(1) if match else None


def matches_hash(presented: str, stored_hash: str | None) -> bool:
    """Porównanie w stałym czasie; dla nieznanego ``key_id`` (``stored_hash=None``) porównuje z atrapą i zawsze zwraca ``False``."""
    expected = stored_hash if stored_hash is not None else _DUMMY_HASH
    ok = hmac.compare_digest(hash_key(presented.strip()).encode("ascii"), expected.encode("ascii", errors="replace"))
    return ok and stored_hash is not None
