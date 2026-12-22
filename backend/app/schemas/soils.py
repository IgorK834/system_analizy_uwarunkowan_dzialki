"""Kontrakt sekcji ``soils``: kontury glebowe z Mapy glebowo-rolniczej GUGiK pod punktami próbkowania działki (#321, AU-215, ADR-074).

Statusy rozłączne ``available | no_match | no_coverage | unavailable | unknown`` (ADR-050). Sekcja jest punktowa: nie ma pola, udziału
procentowego ani odległości (zasada „małej skali” właściciela, ADR-064). Kody kompleksu i typu gleby są przekazywane dosłownie. Brak
konturu w zasięgu opracowania to ``no_match`` (nie „brak gleb”), punkty poza zasięgiem to ``no_coverage``, a błąd źródła to
``unavailable`` — nigdy „brak ograniczeń”. ``not_covered`` wylicza jawnie, czego sekcja nie obejmuje (w tym klimatu — ``contract_required``).
"""

from __future__ import annotations

from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.soils import NOT_COVERED, SOILS_DISCLAIMER
from app.schemas.bdot_context import BdotContextStatus
from app.schemas.source import SourceMetadata

SOILS_RESULT_SCHEMA_VERSION = "1.0"

_STATUS_DESCRIPTION = (
    "available — co najmniej jeden kontur glebowy pod punktem próbkowania działki; no_match — punkty w zasięgu opracowania, ale bez konturu "
    "(nie dowodzi braku gleb); no_coverage — wszystkie sprawdzone punkty poza zasięgiem opracowania; unavailable — błąd usługi albo zmiana "
    "kontraktu (także gdy część punktów nie została sprawdzona i nic nie znaleziono); unknown — zapis sprzed tej sekcji."
)


class SoilContourItem(BaseModel):
    item_id: str = Field(description="Stabilny identyfikator konturu w usłudze (LOKALNYID; ESRI_OID zmienia się przy każdym zapytaniu).")
    complex_code: str | None = Field(default=None, description="Kod kompleksu przydatności rolniczej (pole KOMPLEKS) bez interpretacji.")
    type_subtype: str | None = Field(default=None, description="Kod typu/podtypu gleby (pole TYPPODTYP) bez interpretacji.")
    substrate: list[str] = Field(default_factory=list, description="Kody podłoża (PODLOZE1..5).")
    skeleton: list[str] = Field(default_factory=list, description="Kody szkieletowości (SZKIELETOWOSC1..5).")
    organic_soil: list[str] = Field(default_factory=list, description="Rodzaje gleby organicznej (RODZAJGLEBYORGANICZNEJ1..5).")
    source_study: str | None = Field(default=None, description="Opracowanie źródłowe konturu (pole ZRODLO, np. Mgr5000).")
    currency_date: str | None = Field(default=None, description="Stan opracowania wg źródła (AKTUALNOSC, tekst jak w usłudze); null — brak.")
    version_date: date | None = Field(default=None, description="Data wersji obiektu wektorowego (WERSJAOBIEKTU), nie data pomiaru gleby.")
    flooded_area: bool | None = Field(default=None, description="Czy teren zalewowy wg pola TERENZALEWOWY; null — brak informacji.")
    remarks: str | None = None
    points_hit: int = Field(ge=1, description="W ilu punktach próbkowania kontur został wskazany.")


class SoilsResult(BaseModel):
    schema_version: str = SOILS_RESULT_SCHEMA_VERSION
    status: BdotContextStatus = Field(description=_STATUS_DESCRIPTION)
    reason_code: str | None = None
    points_total: int | None = Field(default=None, ge=0, description="Liczba punktów próbkowania działki.")
    points_checked: int | None = Field(default=None, ge=0, description="Liczba punktów, o które usługa odpowiedziała.")
    probe_method: Literal["wms_point_probe"] = "wms_point_probe"
    contours: list[SoilContourItem] = Field(default_factory=list)
    not_covered: list[str] = Field(
        default_factory=lambda: list(NOT_COVERED),
        description="Klucze zagadnień, których sekcja NIE obejmuje (etykiety w shared/labels.pl.json, grupa soils_not_covered).",
    )
    interpretation_note: str = Field(default=SOILS_DISCLAIMER)
    source: SourceMetadata | None = None
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        if self.status == "available" and not self.contours:
            raise ValueError("Wynik available wymaga co najmniej jednego konturu.")
        if self.status != "available" and self.contours:
            raise ValueError("Bez statusu available lista konturów musi być pusta — brak danych to nie brak gleb.")
        if self.points_total is not None and self.points_checked is not None and self.points_checked > self.points_total:
            raise ValueError("Liczba sprawdzonych punktów nie może przekraczać liczby punktów próbkowania.")
        if self.status != "unknown" and self.source is None:
            raise ValueError("Wynik sekcji gleb musi zachować provenance źródła.")
        if self.status not in {"available", "unknown"} and self.reason_code is None:
            raise ValueError("Status inny niż available wymaga reason_code.")
        return self
