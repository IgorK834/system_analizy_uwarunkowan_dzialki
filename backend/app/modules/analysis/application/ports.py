"""Porty (protokoły) modułu ``analysis``.

Definiuje kontrakt repozytorium snapshotów analizy. Importuje wyłącznie
``app.shared`` (i ewentualnie własne typy domenowe) — zgodnie z regułami
zależności warstwy aplikacyjnej.
"""

from __future__ import annotations

from typing import Mapping, Protocol

from app.modules.analysis.domain.accessibility import IsochroneResult, PoiPoint, RouteResult, Snap
from app.shared.provenance import Provenance


class AnalysisSnapshotWriter(Protocol):
    """Port zapisu niezmiennego snapshotu wyniku analizy."""

    def persist(self, snapshot_json: str, provenance: Provenance) -> int: ...


class AnalysisCaseRunner(Protocol):
    """Port pojedynczego uruchomienia analizy dla powtarzalnego eksperymentu.

    Adapter otrzymuje wyłącznie wejście i zamrożone obserwacje źródeł. Pole
    ``expected`` należy do warstwy porównującej i nie może być przekazywane do
    implementacji tego portu.
    """

    def analyze(self, case_input: Mapping[str, object]) -> Mapping[str, object]: ...


class RouteProvider(Protocol):
    """Port dostawcy routingu (BK-803): trasa po sieci i izochrony — bez udawania izochrony kołowym buforem.

    ``route`` zwraca ``RouteResult`` z ``mode``, ``duration_s``, ``distance_m``, ``reachable``, ``geometry`` oraz
    ``source``/``version``. Brak połączenia to ``reachable=False`` z ``duration_s=None``, nigdy czas 0. Wersje silnika, sieci i
    profilu muszą być dostępne (``engine_version``, ``network_version``, ``profile_version``), bo snapshot wiąże wynik z nimi.
    """

    engine_version: str
    network_version: str
    profile_version: str

    def snap(self, mode: str, x: float, y: float) -> Snap | None: ...

    def route(self, mode: str, origin: tuple[float, float], destination: tuple[float, float]) -> RouteResult: ...

    def isochrones(self, mode: str, origin: tuple[float, float], minutes: tuple[int, ...]) -> tuple[IsochroneResult, ...]: ...


class PoiProvider(Protocol):
    """Port źródła punktów usług (szkoły, przystanki) z wersją zbioru; kategorie i kontrakt określa katalog źródeł."""

    version: str

    def nearby(self, x: float, y: float, radius_m: float, categories: tuple[str, ...]) -> tuple[PoiPoint, ...]: ...
