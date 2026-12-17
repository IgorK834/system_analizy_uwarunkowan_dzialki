"""Plan zasilenia demo: gminy, zakresy importu i kody wyjścia (bez wejścia/wyjścia, w pełni testowalny)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_INCOMPLETE = 3
"""Jak w ``python -m app.modules.imports``: 3 — import niepełny, to samo polecenie można uruchomić ponownie."""


@dataclass(frozen=True)
class DemoCommune:
    """Gmina demonstracyjna.

    ``terc`` (6 cyfr) identyfikuje akt POG w Rejestrze Urbanistycznym, ``teryt`` (7 cyfr, z rodzajem gminy) wyznacza zakres
    słownika adresowego. ``city`` to nazwa miejscowości w adresach (podpowiedzi).
    """

    terc: str
    teryt: str
    name: str
    city: str
    reason: str

    def __post_init__(self) -> None:
        if not (self.terc.isdigit() and len(self.terc) == 6):
            raise ValueError(f"TERC {self.terc!r} musi mieć 6 cyfr")
        if not (self.teryt.isdigit() and len(self.teryt) == 7 and self.teryt.startswith(self.terc)):
            raise ValueError(f"TERYT {self.teryt!r} musi mieć 7 cyfr i zaczynać się od TERC {self.terc}")


# Trzy gminy korpusu referencyjnego z obszaru widoku 3D (ADR-032), które mają akt POG w Rejestrze Urbanistycznym (Bielsko-Biała,
# Legnica, Warszawa), oraz dwa miasta spoza korpusu z aktem POG (`binding`) o małym słowniku adresowym. Pozostałe gminy obszaru 3D
# nie mogą być gminami demo: Kraków, Pisz, Ruciane-Nida i Czarny Bór nie mają aktu POG w RU (wykaz z 2026-12-08). Paczka adresowa
# Warszawy ma ok. 3,4 GiB po rozpakowaniu, więc przekracza domyślny limit 2 GiB (ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES);
# decyzja właściciela D-19: limit jest podniesiony wyłącznie w środowisku usługi `demo-seed` (docker-compose.yml). Uzasadnienie
# i pomiary: docs/operations/demo.md.
DEMO_COMMUNES: tuple[DemoCommune, ...] = (
    DemoCommune("246101", "2461011", "Bielsko-Biała", "Bielsko-Biała", "korpus: 7 działek; przewodnik dla recenzenta; obszar 3D"),
    DemoCommune("026201", "0262011", "Legnica", "Legnica", "korpus: 5 działek; obszar 3D"),
    DemoCommune("146501", "1465011", "Warszawa", "Warszawa", "korpus: 4 działki; badanie wydajności (#353); obszar 3D; największy słownik adresowy"),
    DemoCommune("240301", "2403011", "Cieszyn", "Cieszyn", "poza korpusem; sąsiad Bielska-Białej; POG obowiązujący"),
    DemoCommune("200901", "2009011", "Sejny", "Sejny", "poza korpusem; mała gmina miejska; POG obowiązujący"),
)


def terc_arguments(communes: Iterable[DemoCommune]) -> list[str]:
    """Argumenty ``--terc`` polecenia ``pog-national``."""
    arguments: list[str] = []
    for commune in communes:
        arguments += ["--terc", commune.terc]
    return arguments


def covers(existing_scope: str, wanted_scope: str) -> bool:
    """Czy zakres ``existing_scope`` (2, 4 albo 7 cyfr) obejmuje ``wanted_scope`` (prefiks TERYT)."""
    return wanted_scope.startswith(existing_scope)


def merge_address_scopes(existing: Sequence[str], wanted: Sequence[str]) -> tuple[list[str], list[str]]:
    """Zwraca ``(zakresy do synchronizacji, brakujące zakresy demo)``.

    Pełna synchronizacja słownika publikuje wydanie zawierające **tylko** podane zakresy, więc dotychczasowe zakresy
    aktywnego wydania są zachowywane (suma), a zakresy demo już objęte przez któryś z nich nie są dodawane drugi raz.
    Gdy brakujących zakresów nie ma, wydania nie trzeba zmieniać.
    """
    missing = [scope for scope in wanted if not any(covers(item, scope) for item in existing)]
    if not missing:
        return list(existing), []
    return [*existing, *missing], missing
