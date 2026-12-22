"""Adapter wykazu aktów MPZP gminy i dokumentów formalnych z publicznego API Rejestru Urbanistycznego (Task 28.10).

Dwa żądania (kontrakt: ``docs/data_sources/ru_contracts.md``, „Strona aktu RU”):

* ``POST /api/public/published/query`` z ``tercCodeList`` — wiersze aktów MPZP gminy (bez numeru uchwały);
* ``GET /api/public/published/{publishedActId}/download`` — plik GML aktu, z którego czytane są wyłącznie
  ``app:DokumentFormalny`` (numer, tytuł, daty, ``lacze``, relacje) i identyfikator aktu. Geometria i rysunki są
  pomijane (plik jest strumieniowo parsowany z odrzuceniem DTD/encji, zob. ``app.shared.safe_xml``).

Klient (``RuPublishedClient``) rozstawia żądania (``RU_PUBLISHED_MIN_INTERVAL_SECONDS``), zna 429 i trzyma allowlistę
hosta. Wykaz gminy i dokumenty aktu zostają w pamięci procesu (``cache_ttl_seconds``); wyniki błędne nie są pamiętane.
"""

from __future__ import annotations

import io
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Any, Final, Protocol
from xml.etree import ElementTree

from app.modules.imports.composition import OgcContractError, OgcError, OgcLimitError, OgcTransportError, RuDownloadError
from app.modules.planning.application.resolution_lookup import (
    CatalogContractError,
    CatalogListing,
    CatalogUnavailable,
)
from app.modules.planning.domain.mpzp_acts import RuDocumentRecord
from app.modules.planning.domain.resolution_lookup import ActDocuments, RuListedAct
from app.modules.planning.infrastructure.ru_mpzp_acts import NS_APP, parse_document
from app.shared.safe_xml import iterparse_safe

logger = logging.getLogger(__name__)

NS_APP_LEGACY: Final[str] = "https://www.gov.pl/static/zagospodarowanieprzestrzenne/schemas/app/2.0"
_APP_NAMESPACES: Final[frozenset[str]] = frozenset({NS_APP, NS_APP_LEGACY})
_UTF8_BOM: Final[bytes] = b"\xef\xbb\xbf"
_DEFAULT_MAX_NODES: Final[int] = 8_000_000
_MAX_DOCUMENTS_PER_ACT: Final[int] = 200

# Kody przyczyn z ``RuDownloadError``: transportowe i limity → ``unavailable``, kształt odpowiedzi → ``unknown``.
_DOWNLOAD_UNAVAILABLE: Final[frozenset[str]] = frozenset({"rate_limited", "transport", "download_failed", "too_large"})


class PublishedClient(Protocol):
    """Fragment ``RuPublishedClient`` używany przez adapter (ułatwia testy bez sieci)."""

    def list_acts(self, versions: str = ..., *, plan_type: str = ..., sort_direction: str = ..., terc_codes: Sequence[str] = ..., parcel_identifier: str | None = ...) -> Any: ...

    def download_gml(self, published_act_id: int) -> Any: ...


def parse_act_documents(
    content: bytes,
    *,
    published_act_id: int,
    url: str,
    sha256: str | None = None,
    fetched_at: datetime | None = None,
    max_nodes: int = _DEFAULT_MAX_NODES,
) -> ActDocuments:
    """Dokumenty formalne i identyfikator aktu z pliku GML RU (przestrzeń nazw APP 3.0 albo 2.0).

    Pliki w APP 2.0 są sprowadzane do 3.0 przez zamianę przestrzeni nazw na zserializowanym dokumencie (te same nazwy
    elementów). Błąd składni, DTD/encje i nadmiar węzłów podnoszą ``CatalogContractError``.
    """
    body = content.removeprefix(_UTF8_BOM)
    documents: list[RuDocumentRecord] = []
    act_identifier: str | None = None
    nodes = 0
    try:
        for _event, element in iterparse_safe(io.BytesIO(body)):
            nodes += 1
            if nodes > max_nodes:
                raise CatalogContractError("xml_too_large", "Plik GML aktu ma więcej węzłów niż dozwolono.")
            namespace, _, local = element.tag[1:].partition("}") if element.tag.startswith("{") else ("", "", element.tag)
            if namespace not in _APP_NAMESPACES:
                continue
            if local == "DokumentFormalny":
                raw = ElementTree.tostring(element)
                if namespace == NS_APP_LEGACY:
                    raw = raw.replace(NS_APP_LEGACY.encode(), NS_APP.encode())
                record = parse_document(raw)
                if record is not None and len(documents) < _MAX_DOCUMENTS_PER_ACT:
                    documents.append(record)
                element.clear()
            elif local == "AktPlanowaniaPrzestrzennego":
                if act_identifier is None:
                    act_identifier = _act_identifier(element, namespace)
                element.clear()
    except CatalogContractError:
        raise
    except ElementTree.ParseError as exc:
        raise CatalogContractError("xml_invalid", f"Plik GML aktu nie jest poprawnym XML: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 - np. RuContractError z parsera dokumentu
        raise CatalogContractError("document_unparseable", f"{type(exc).__name__}: {exc}") from exc
    if not documents and nodes == 0:
        raise CatalogContractError("xml_empty", "Plik GML aktu jest pusty.")
    return ActDocuments(
        published_act_id=published_act_id,
        act_identifier=act_identifier,
        documents=tuple(documents),
        url=url,
        sha256=sha256,
        fetched_at=fetched_at,
        size_bytes=len(content),
    )


def _act_identifier(element: ElementTree.Element, namespace: str) -> str | None:
    ident = element.find(f"{{{namespace}}}idIIP/{{{namespace}}}Identyfikator")
    if ident is None:
        return None
    space = ident.find(f"{{{namespace}}}przestrzenNazw")
    local = ident.find(f"{{{namespace}}}lokalnyId")
    if space is None or local is None or not (space.text and local.text):
        return None
    return f"{space.text.strip()}/{local.text.strip()}"


class _TtlStore:
    """Mały cache TTL z limitem wpisów (wątkowo-bezpieczny); wartości błędne nie są tu zapisywane."""

    def __init__(self, *, max_entries: int, ttl_seconds: float, clock: Callable[[], float]) -> None:
        self._max = max_entries
        self._ttl = ttl_seconds
        self._clock = clock
        self._items: OrderedDict[Any, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any | None:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            expires, value = item
            if self._clock() >= expires:
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return value

    def put(self, key: Any, value: Any) -> None:
        with self._lock:
            self._items[key] = (self._clock() + self._ttl, value)
            self._items.move_to_end(key)
            while len(self._items) > self._max:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


class RuPublishedActCatalog:
    """Implementacja ``RuActCatalog`` na publicznym API RU (zasób ``ru_published`` źródła ``mpzp_ru``)."""

    def __init__(
        self,
        client: PublishedClient,
        *,
        base_url: str,
        cache_ttl_seconds: float = 6 * 3600,
        max_listings: int = 256,
        max_documents: int = 4096,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        plan_type: str = "LOCAL_SPATIAL_DEVELOPMENT_PLAN",
        max_nodes: int = _DEFAULT_MAX_NODES,
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._now = now
        self._plan_type = plan_type
        self._max_nodes = max_nodes
        self._listings = _TtlStore(max_entries=max_listings, ttl_seconds=cache_ttl_seconds, clock=clock)
        self._documents = _TtlStore(max_entries=max_documents, ttl_seconds=cache_ttl_seconds, clock=clock)
        self._gate = threading.Lock()  # jedno szukanie na raz: przepustnica klienta i tak serializuje żądania

    def clear(self) -> None:
        self._listings.clear()
        self._documents.clear()

    # --- wykaz ---------------------------------------------------------------------------------------------

    def list_commune_acts(self, terc6: str) -> CatalogListing:
        cached = self._listings.get(terc6)
        if cached is not None:
            return cached  # type: ignore[no-any-return]
        with self._gate:
            cached = self._listings.get(terc6)
            if cached is not None:
                return cached  # type: ignore[no-any-return]
            try:
                listing = self._client.list_acts(
                    "CURRENT", plan_type=self._plan_type, sort_direction="asc", terc_codes=[terc6]
                )
            except OgcContractError as exc:
                raise CatalogContractError("listing_contract", str(exc)) from exc
            except (OgcTransportError, OgcLimitError, OgcError) as exc:
                raise CatalogUnavailable("listing_transport", str(exc)) from exc
            except Exception as exc:  # noqa: BLE001 - nieznany błąd klienta to niedostępność, nie „brak aktów”
                raise CatalogUnavailable("listing_error", f"{type(exc).__name__}: {exc}") from exc
            result = CatalogListing(
                acts=tuple(_listed(act) for act in listing.acts if act.terc[:6] == terc6),
                complete=bool(listing.complete),
                url=f"{self._base_url}/query",
                fetched_at=self._now(),
                incomplete_reason=listing.incomplete_reason,
            )
            if result.complete:
                self._listings.put(terc6, result)
            return result

    def parcel_act_ids(self, parcel_identifier: str) -> frozenset[int]:
        """Akty, które RU wskazuje dla identyfikatora działki (wykaz z ``parcelIdentifier``); tylko wskazówka kolejności."""
        cached = self._listings.get(("parcel", parcel_identifier))
        if cached is not None:
            return cached  # type: ignore[no-any-return]
        with self._gate:
            try:
                listing = self._client.list_acts(
                    "CURRENT", plan_type=self._plan_type, sort_direction="asc", parcel_identifier=parcel_identifier
                )
            except OgcContractError as exc:
                raise CatalogContractError("parcel_listing_contract", str(exc)) from exc
            except OgcError as exc:
                raise CatalogUnavailable("parcel_listing_transport", str(exc)) from exc
            except Exception as exc:  # noqa: BLE001
                raise CatalogUnavailable("parcel_listing_error", f"{type(exc).__name__}: {exc}") from exc
            ids = frozenset(act.published_act_id for act in listing.acts)
            if listing.complete:
                self._listings.put(("parcel", parcel_identifier), ids)
            return ids

    # --- dokumenty -----------------------------------------------------------------------------------------

    def cached_documents(self, published_act_id: int) -> ActDocuments | None:
        value = self._documents.get(published_act_id)
        return value  # type: ignore[no-any-return]

    def fetch_act_documents(self, act: RuListedAct) -> ActDocuments:
        cached = self.cached_documents(act.published_act_id)
        if cached is not None:
            return cached
        with self._gate:
            try:
                download = self._client.download_gml(act.published_act_id)
            except RuDownloadError as exc:
                if exc.code in _DOWNLOAD_UNAVAILABLE:
                    raise CatalogUnavailable(f"download_{exc.code}", str(exc)) from exc
                raise CatalogContractError(f"download_{exc.code}", str(exc)) from exc
            except OgcContractError as exc:
                raise CatalogContractError("download_contract", str(exc)) from exc
            except Exception as exc:  # noqa: BLE001
                raise CatalogUnavailable("download_error", f"{type(exc).__name__}: {exc}") from exc
            documents = parse_act_documents(
                download.content,
                published_act_id=act.published_act_id,
                url=download.url,
                sha256=download.sha256 or None,
                fetched_at=download.fetched_at,
                max_nodes=self._max_nodes,
            )
            self._documents.put(act.published_act_id, documents)
            return documents


def _listed(act: Any) -> RuListedAct:
    return RuListedAct(
        published_act_id=act.published_act_id,
        terc=act.terc,
        title=act.title,
        status_text=act.status_text,
        legal_status=act.legal_status,
        valid_from=act.valid_from,
        publish_date=act.publish_date,
        commune=act.commune,
    )


__all__ = ["RuPublishedActCatalog", "parse_act_documents"]
