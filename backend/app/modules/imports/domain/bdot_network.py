"""BDOT10k: ścieżki piesze (``OT_SKRP_L``) i przystanki (``OT_OIKM_P``) — dane sieci dla dostępności (BK-803).

Klasy są w każdej paczce powiatowej, ale do iteracji 2 nie były importowane. Kontrakt zmierzony na paczce Kraków (2026-11-05):

* ``OT_SKRP_L`` — 21 893 odcinków: *aleja lub pasaż* 21 251, *ścieżka* 556, *droga dla rowerów* 86 (pola ``rodzaj``, ``polozenie``,
  ``kategoriaIstnienia``, ``materialNawierzchni``, ``szerokosc``);
* ``OT_OIKM_P`` — 1 769 punktów: *przystanek autobusowy lub tramwajowy* 1 728, *stacja lub przystanek kolejowy* 26 i *lądowisko dla
  helikopterów* 5 (to nie jest przystanek — pomijane z powodem ``not_a_stop``).

#322 (strefy ochronne): ``OT_KUSC_A`` (kompleks sakralny) — w paczce Kraków kompleksy o ``rodzaj`` *cmentarz komunalny*, *cmentarz wojenny* i
*cmentarz wyznaniowy* są cmentarzami dla ludzi; *zespół sakralny lub klasztorny* i *cmentarz dla zwierząt* są pomijane z powodem
``not_a_cemetery``. Klasa nie ma ``kategoriaIstnienia`` — obiekt w paczce jest istniejący.

Pole ``nazwa`` przystanku jest tekstem wolnym, więc — zgodnie z zasadą importu BDOT10k (dane osobowe nie wchodzą do bazy) — **nie jest
czytane**; punkt niesie wyłącznie rodzaj. Klasa nieobecna w paczce (starszy wycinek) to ``None`` (nieustalona), a nie „brak przystanków”.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import datetime
from typing import Final

PATH_LAYER: Final[str] = "OT_SKRP_L"
STOP_LAYER: Final[str] = "OT_OIKM_P"
# #322: kompleksy sakralne ``OT_KUSC_A``; importowane są tylko cmentarze dla ludzi (cmentarz komunalny, wojenny, wyznaniowy). Klasa nie ma
# pola ``kategoriaIstnienia`` ani nazwy w modelu importu (nazwa to tekst wolny, więc nie jest czytana).
CEMETERY_LAYER: Final[str] = "OT_KUSC_A"
# #313: podstacje elektroenergetyczne BDOT10k to obiekty kompleksu przemysłowo-gospodarczego (``OT_KUPG_A`` poligon, ``OT_KUPG_P`` punkt) o
# ``rodzaj`` = *podstacja elektroenergetyczna*; pozostałe rodzaje kompleksu (zakład produkcyjny, oczyszczalnia itd.) są pomijane z powodem
# ``not_a_substation``. Klasa nie ma ``kategoriaIstnienia`` i nie czytamy ``nazwa`` (tekst wolny). Transformatory słupowe (``OT_BUIT_P``) i
# stacje transformatorowe w budynkach (``OT_BUBD_A``) to nie podstacje i nie są importowane.
SUBSTATION_AREA_LAYER: Final[str] = "OT_KUPG_A"
SUBSTATION_POINT_LAYER: Final[str] = "OT_KUPG_P"
SUBSTATION_LAYERS: Final[tuple[str, ...]] = (SUBSTATION_AREA_LAYER, SUBSTATION_POINT_LAYER)
SUBSTATION_KINDS: Final[frozenset[str]] = frozenset({"podstacja elektroenergetyczna"})
REJECT_NOT_A_SUBSTATION: Final[str] = "not_a_substation"
NETWORK_LAYERS: Final[tuple[str, ...]] = (PATH_LAYER, STOP_LAYER, CEMETERY_LAYER, *SUBSTATION_LAYERS)
# Klasy bez pola ``kategoriaIstnienia`` (obiekt w paczce jest istniejący).
NO_EXISTENCE_LAYERS: Final[frozenset[str]] = frozenset({CEMETERY_LAYER, *SUBSTATION_LAYERS})
CEMETERY_KINDS: Final[frozenset[str]] = frozenset({"cmentarz komunalny", "cmentarz wojenny", "cmentarz wyznaniowy"})
REJECT_NOT_A_CEMETERY: Final[str] = "not_a_cemetery"

PATH_KINDS: Final[frozenset[str]] = frozenset({"aleja lub pasaż", "ścieżka", "droga dla rowerów"})
STOP_KINDS: Final[frozenset[str]] = frozenset({"przystanek autobusowy lub tramwajowy", "stacja lub przystanek kolejowy"})

REJECT_UNKNOWN_KIND: Final[str] = "unknown_kind"
REJECT_NOT_A_STOP: Final[str] = "not_a_stop"

# Typy geometrii WKB (ISO i EWKB z flagami wymiaru Z/M): 1 punkt, 2 linia, 3 poligon, 4 multipunkt, 5 multilinia, 6 multipoligon.
_POINT_TYPES: Final[frozenset[int]] = frozenset({1, 4})
_LINE_TYPES: Final[frozenset[int]] = frozenset({2, 5})
_POLYGON_TYPES: Final[frozenset[int]] = frozenset({3, 6})


def wkb_base_type(wkb: bytes) -> int | None:
    """Podstawowy typ geometrii z nagłówka WKB (1–7) albo ``None``, gdy nagłówek jest uszkodzony."""
    if len(wkb) < 5 or wkb[0] not in (0, 1):
        return None
    code = struct.unpack("<I" if wkb[0] == 1 else ">I", wkb[1:5])[0]
    base = (code & 0x0FFFFFFF) % 1000  # ISO: 1001 = Point Z; EWKB: flagi w najwyższych bitach
    return base if 1 <= base <= 7 else None


def is_point(wkb: bytes) -> bool:
    return wkb_base_type(wkb) in _POINT_TYPES


def is_line(wkb: bytes) -> bool:
    return wkb_base_type(wkb) in _LINE_TYPES


def is_polygon(wkb: bytes) -> bool:
    return wkb_base_type(wkb) in _POLYGON_TYPES


@dataclass(frozen=True)
class NetworkFeatureRow:
    """Odcinek ścieżki albo punkt przystanku gotowy do zapisu (bez nazw i uwag)."""

    local_id: str
    class_code: str
    kind: str
    position: str | None
    existence_category: str | None
    geometry_wkb: bytes
    feature_version_at: datetime | None
