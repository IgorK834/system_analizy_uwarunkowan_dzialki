from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from app.db.base import Base
from app.models.types import ClippedString

if TYPE_CHECKING:
    from app.models.analysis_pending_document import AnalysisPendingDocument
    from app.models.infrastructure import Infrastructure
    from app.models.mpzp_zone import MpzpZone
    from app.models.parcel import Parcel
    from app.models.pog_data import PogData
    from app.models.risk import Risk
    from app.models.source_record import SourceRecord


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    parcel_id: Mapped[int] = mapped_column(
        ForeignKey("parcels.id"),
        nullable=False,
        index=True,
    )
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    # Ostatni odczyt wyniku (retencja, #342, migracja 051); NULL = brak odczytu po zapisie (liczy się ``analyzed_at``).
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    cache_valid_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    buildable_area_sqm: Mapped[float | None] = mapped_column(nullable=True)
    warnings: Mapped[list[dict] | None] = mapped_column(JSONB, nullable=True)
    utilities_preview: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Snapshot sekcji rzeźby terenu (BK-301/302). NULL oznacza zapis sprzed
    # BK-301 i jest odczytywany jako status ``unknown`` — nie jako 0 m.
    terrain: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Status i provenance sekcji ryzyka flood/nature (BK-303). NULL oznacza
    # zapis sprzed migracji 023 i jest odczytywany jako status ``unknown``.
    risk_sections: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    # Akty MPZP wskazane przez KIMPZP i status źródła (AU-004, migracja 032).
    # NULL = zapis sprzed AU-004 — odczyt zwraca brak sekcji, nie „brak planu”.
    mpzp_discovery: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Akty MPZP przecinające działkę z RU i KIMPZP (AU-101, migracja 033). NULL = zapis sprzed AU-101 — odczyt
    # zwraca pustą listę, a o braku aktu świadczy dopiero ``mpzp_status`` (migracja 034, AU-103).
    mpzp_acts: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    # Rozłączny stan ustalenia MPZP (AU-103, migracja 034). NULL = zapis sprzed AU-103 — brak stanu, nie „brak planu”.
    mpzp_status: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Przepisy ogólne planu per akt (migracja 062); ``NULL`` = brak (także zapis starszy i tryb legacy).
    mpzp_general_provisions: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    # Zamrożona specyfikacja map raportu (BK-503, ADR-010): geometrie EPSG:2180,
    # kadr, tryb, kolejność warstw, style, font, wydania i hash semantyczny.
    # NULL = zapis sprzed migracji 025; raport odtwarza wtedy mapy z danych
    # snapshotu analizy i bieżącej konfiguracji, z jawną adnotacją w PDF.
    report_map_snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Podkład ortofoto map raportu (#334, ADR-039): PNG w EPSG:2180 zszyty z kafli WMTS przy zapisie analizy;
    # opis (SHA-256, zasięg, zoom, licencja, atrybucja, data pobrania) leży w ``report_map_snapshot.render_config.basemap``.
    # NULL = brak podkładu (wyłączony, niedostępny albo zapis sprzed migracji 049) — raport mówi to wprost.
    # Ładowany leniwie: nie trafia do zapytań o analizę, tylko do renderowania map PDF.
    report_basemap_png: Mapped[bytes | None] = deferred(mapped_column(LargeBinary, nullable=True))
    # Trwała macierz kompletności i świeżości sekcji (BK-504, ADR-011), wystawiona
    # przy zapisie analizy z jawnym punktem odniesienia (analyzed_at) i wersją
    # polityki. NULL = zapis sprzed migracji 026: odczyt odtwarza ocenę bieżącą
    # polityką, oznacza ją ``origin=reconstructed`` i nie zapisuje wstecz.
    section_quality: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Kompletność analizy i komunikat nagłówkowy (AU-104, migracja 035): ile sekcji w zakresie sprawdzono i których
    # brakuje, według reguły ``completeness/1.0``. NULL = zapis sprzed AU-104: odczyt odtwarza kompletność z macierzy
    # jakości (``origin=reconstructed``) i nie zmienia zapisanego ``status``.
    completeness: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Kontekst drogowy i zabudowa sąsiednia z lokalnego wydania BDOT10k (migracja 036). NULL = zapis sprzed wydania
    # sekcji: odczyt zwraca status ``unknown`` (nie „brak drogi”, nie „brak budynków”).
    land_cover: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Skład terenu z kilku działek albo wielokąta (AU-211, migracja 041). NULL = analiza pojedynczej działki.
    area_composition: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Nieosobowe dane ewidencyjne EGiB (AU-212, migracja 042). NULL = zapis sprzed sekcji: odczyt daje ``unknown``.
    egib: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Opcjonalne konteksty P2 (BK-802…BK-805, migracja 043): jeden słownik {market, accessibility, permits, additional_constraints}.
    # NULL albo brak klucza = zapis sprzed sekcji: odczyt daje ``unknown`` (nie „brak transakcji”, nie „brak ograniczeń”).
    optional_contexts: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    road_context: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    neighbour_buildings: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    data_release_ids: Mapped[list[int] | None] = mapped_column(JSONB, nullable=True)
    result_contract_version: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cache_signature: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)

    # Pola trybu ręcznego wznowienia (status='waiting_for_zone_symbol'), gdy
    # discover_mpzp zwraca brak_wektorow=True. Bajty i wersja dokumentu są
    # przypinane w chwili wstrzymania (``AnalysisPendingDocument``, BK-204);
    # URL służy wyłącznie do prezentacji, resume nie pobiera go ponownie.
    pending_uchwala_url: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )
    pending_plan_id: Mapped[str | None] = mapped_column(ClippedString(120), nullable=True)
    pending_zone_symbol_candidates: Mapped[list | None] = mapped_column(
        JSONB, nullable=True
    )
    # 50 znaków (migracja 027): symbol kanoniczny ma do 40 znaków (PV3-04).
    resolved_zone_symbol: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )

    parcel: Mapped[Parcel] = relationship(back_populates="analyses")
    mpzp_zones: Mapped[list[MpzpZone]] = relationship(back_populates="analysis")
    pog_data: Mapped[list[PogData]] = relationship(back_populates="analysis")
    infrastructure_records: Mapped[list[Infrastructure]] = relationship(
        back_populates="analysis"
    )
    risk_records: Mapped[list[Risk]] = relationship(back_populates="analysis")
    source_records: Mapped[list[SourceRecord]] = relationship(back_populates="analysis")
    pending_document: Mapped[AnalysisPendingDocument | None] = relationship(
        back_populates="analysis",
        uselist=False,
        passive_deletes=True,
    )
