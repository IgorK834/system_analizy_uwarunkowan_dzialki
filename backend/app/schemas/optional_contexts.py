"""Wersja pakietu opcjonalnych kontekstów P2 (BK-802…BK-805) w snapshocie analizy i kluczu cache.

Pakiet łączy kontrakty ``market`` (RCN), ``accessibility``, ``permits`` i ``additional_constraints``. Zmiana któregokolwiek z nich
podnosi tę wersję, więc zapis ze starym kształtem nie jest serwowany jako trafienie cache.
"""

from __future__ import annotations

from typing import Final

# 1.0 (BK-802): sekcja ``market``. 1.1 (BK-805): ``additional_constraints`` (macierz ośmiu klas). 1.2 (BK-803, BK-804):
# ``accessibility`` i ``permits`` (domyślnie research/unavailable do czasu potwierdzenia kanałów).
# 1.3 (#391): ``power_lines`` (linie energetyczne BDOT10k; lokalna sekcja informacyjna zapisywana razem z pakietem).
# 1.3.1 (#315): ``landslides`` (osuwiska SOPO10k PIG-PIB; sekcja sieciowa wchodząca do macierzy jakości).
# 1.4 (#314): ``heritage`` (zabytki i ochrona archeologiczna z rejestrów NID; sekcja informacyjna zapisywana razem z pakietem).
# 1.5 (#320): ``geology`` (warunki budowlane 1:300 000, obiekty CBDH i otwory CBDG z PIG-PIB; sekcja sieciowa w macierzy jakości).
# 1.6 (#322): ``special_zones`` (obszary CPK, cmentarze BDOT10k, rejestr uzdrowisk, tereny zamknięte; trzy sekcje sieciowe/lokalne w macierzy jakości).
# 1.7 (#313): ``power_lines.nearest_substation`` (najbliższa podstacja BDOT10k, odległość zaokrąglona do 10 m; schemat power_lines 1.1).
# 1.8 (#319): ``nuisances`` (hałas i powietrze odnotowane z ``additional_constraints``, azbest z Bazy Azbestowej; jedna sekcja sieciowa w macierzy jakości).
# 1.9 (#321): ``soils`` (kontury glebowe z Mapy glebowo-rolniczej GUGiK; sekcja sieciowa w macierzy jakości).
OPTIONAL_CONTEXTS_SCHEMA_VERSION: Final[str] = "1.9"
OPTIONAL_CONTEXT_KEYS: Final[tuple[str, ...]] = (
    "market", "accessibility", "permits", "additional_constraints", "power_lines", "landslides", "heritage", "geology", "soils", "special_zones", "nuisances",
)
