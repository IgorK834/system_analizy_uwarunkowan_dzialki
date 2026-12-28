"""Stronicowanie ``query`` ArcGIS REST, gdy usługa obcina odpowiedź (``exceededTransferLimit``).

Pierwsze żądanie jest takie samo jak bez stronicowania; dopiero obcięta odpowiedź uruchamia dalsze pobieranie:
``returnIdsOnly`` (pełna lista identyfikatorów, której limit rekordów nie obcina), potem strony ``resultOffset`` +
``resultRecordCount`` posortowane po identyfikatorze (``orderByFields``). Wynik jest przyjmowany tylko wtedy, gdy zbiór
identyfikatorów ze stron jest równy liście z usługi, bez powtórzeń. Obcięta odpowiedź (kolejność nieustalona) i lista
identyfikatorów służą wyłącznie sterowaniu i kontroli — do skrótu treści wchodzą tylko uporządkowane strony. Przekroczenie
limitu stron, rekordów, bajtów albo czasu to wynik niepełny (``PagingError``), nigdy częściowa lista.
"""

from __future__ import annotations

import hashlib
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, TypeGuard

PagingFailure = Literal["unsupported", "limit", "inconsistent", "contract"]


class PagingError(Exception):
    def __init__(self, kind: PagingFailure, message: str) -> None:
        super().__init__(message)
        self.kind: PagingFailure = kind


@dataclass(frozen=True)
class PagingLimits:
    """Twarde limity jednego stronicowanego zapytania; ``max_pages`` nie liczy pierwszej odpowiedzi ani listy identyfikatorów."""

    max_pages: int = 5
    max_records: int = 5_000
    max_total_bytes: int = 32 * 1024 * 1024
    total_timeout_seconds: float = 30.0
    request_timeout_seconds: float = 30.0


@dataclass(frozen=True)
class PagedResponse:
    payload: dict[str, Any]
    content_hash: str | None
    size: int


# (parametry, limit czasu żądania albo ``None`` dla limitu klienta) -> sprawdzona odpowiedź z listą cech albo identyfikatorów.
PageFetcher = Callable[[dict[str, str], float | None], PagedResponse]


def query_all(
    fetch: PageFetcher,
    params: dict[str, str],
    *,
    order_by: str | None,
    limits: PagingLimits,
    monotonic: Callable[[], float] = time.monotonic,
) -> tuple[list[Any], str | None]:
    """Cechy i skrót treści całego zapytania. ``order_by=None`` oznacza warstwę bez stronicowania."""
    started = monotonic()
    first = fetch(params, None)
    if not first.payload.get("exceededTransferLimit"):
        return _features(first), first.content_hash
    page_size = len(_features(first))  # tyle rekordów usługa faktycznie oddaje w jednej odpowiedzi
    if order_by is None or page_size == 0:
        raise PagingError("unsupported", "Odpowiedź przekroczyła limit rekordów, a warstwy nie da się stronicować.")
    total_bytes = first.size

    def follow_up(extra: dict[str, str]) -> PagedResponse:
        nonlocal total_bytes
        remaining = limits.total_timeout_seconds - (monotonic() - started)
        if remaining <= 0:
            raise PagingError("limit", "Stronicowanie przekroczyło łączny limit czasu.")
        response = fetch(extra, min(remaining, limits.request_timeout_seconds))
        total_bytes += response.size
        if total_bytes > limits.max_total_bytes:
            raise PagingError("limit", "Stronicowanie przekroczyło łączny limit bajtów.")
        return response

    ids_params = {k: v for k, v in params.items() if k not in {"outFields", "returnGeometry", "geometryPrecision"}}
    listing = follow_up({**ids_params, "returnIdsOnly": "true"}).payload
    ids = listing.get("objectIds")
    if listing.get("exceededTransferLimit") or not isinstance(ids, list) or not all(_is_id(item) for item in ids):
        raise PagingError("contract", "Lista identyfikatorów obiektów jest niepełna albo nieczytelna.")
    expected = set(ids)
    if len(expected) != len(ids) or len(expected) <= page_size:
        raise PagingError("inconsistent", "Lista identyfikatorów nie zgadza się z obciętą odpowiedzią.")
    if len(ids) > limits.max_records:
        raise PagingError("limit", f"Zapytanie ma {len(ids)} rekordów, więcej niż limit {limits.max_records}.")
    if math.ceil(len(ids) / page_size) > limits.max_pages:
        raise PagingError("limit", f"Zapytanie wymaga więcej niż {limits.max_pages} stron.")

    features: list[Any] = []
    seen: set[int] = set()
    hashes: list[str] = []
    pages = 0
    while len(features) < len(expected):
        if pages >= limits.max_pages:
            raise PagingError("limit", f"Zapytanie wymaga więcej niż {limits.max_pages} stron.")
        response = follow_up(
            {**params, "orderByFields": order_by, "resultOffset": str(len(features)), "resultRecordCount": str(page_size)}
        )
        pages += 1
        batch = _features(response)
        for feature in batch:
            attrs = feature.get("attributes") if isinstance(feature, dict) else None
            ident = attrs.get(order_by) if isinstance(attrs, dict) else None
            if not _is_id(ident):
                raise PagingError("contract", f"Cecha bez identyfikatora {order_by}.")
            if ident in seen:
                raise PagingError("inconsistent", "Ten sam obiekt wystąpił w wynikach więcej niż raz.")
            seen.add(ident)
        features.extend(batch)
        if response.content_hash:
            hashes.append(response.content_hash)
        if not batch or not response.payload.get("exceededTransferLimit"):
            break
    if seen != expected:
        raise PagingError("inconsistent", "Strony nie zawierają dokładnie obiektów z listy identyfikatorów.")
    digest = hashlib.sha256("\n".join(hashes).encode()).hexdigest() if len(hashes) == pages else None
    return features, digest


def _features(response: PagedResponse) -> list[Any]:
    features = response.payload.get("features")
    if not isinstance(features, list):
        raise PagingError("contract", "Odpowiedź REST nie ma listy cech.")
    return features


def _is_id(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)
