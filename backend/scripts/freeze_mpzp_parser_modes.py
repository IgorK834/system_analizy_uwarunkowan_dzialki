"""Zamrożony wynik parsera MPZP w trybach deterministycznych (PV3-14): punkt odniesienia regresji.

Uruchamia ``parse_mpzp_document`` na dokumentach regresji parsera (``tests/fixtures/mpzp``) w trybie
zakresu ``legacy`` i ``blocks`` i zapisuje wynik (kontrakt parsera i snapshot strefy API) do
``tests/fixtures/mpzp_parser_modes/frozen_parse_results.json``. Plik zamrożono 2026-10-05 na kodzie
SPRZED wprowadzenia flagi ``MPZP_PARSER_MODE``; test ``test_mpzp_parser_modes`` wymaga, żeby tryb
``legacy`` (domyślny) i ``v3`` dawały identyczny wynik. Ponowne zamrożenie jest dozwolone wyłącznie
przy świadomej zmianie parsera (z podniesieniem ``MPZP_RESULT_SCHEMA_VERSION``).

Ponowne zamrożenia: 2026-10-05, PV3-21 (``mpzp-parser/3.1-det``, kontrakt 2.6) — jeden silnik zapisów
opisowych; zmieniły się wyłącznie parametry opisowe trzech dokumentów (Łódź: przeznaczenie z listy po
etykiecie i pełne „4,0 m” w zakazie; Poznań: drugie przeznaczenie uzupełniające; Kraków, tryb ``legacy``:
trzy zakazy przełamane w wierszu) oraz wersja parsera w evidence. Wartości liczbowe — bez zmian.

2026-10-10, AU-102 (``mpzp-parser/3.2-det``, kontrakt 3.0) — zakresy symboli, więcej zwrotów opisowych i jawne
powody braku sekcji. Przegląd różnic względem poprzedniego zamrożenia: wyłącznie DODANE ustalenia opisowe
(dopuszczenia: ``dopuszcza się…`` / ``dopuszczenie…`` także w wierszach przełamanych; przeznaczenie
z ``o podstawowym przeznaczeniu pod…`` w Krakowie Morelowej), jedna korekta strony dowodu (Bielsko, tryb blokowy:
strona z bloku, nie z pierwszego zdania o tej treści w dokumencie), kod ``SCANNED_NO_OCR`` zamiast
``ZONE_SECTION_NOT_FOUND`` dla skanu bez tekstu oraz wersja parsera w evidence. Żadna wartość liczbowa ani
żadna wcześniej zwrócona wartość opisowa nie zniknęła ani nie zmieniła się.

2026-11-24, MP-11 (``mpzp-parser/3.2-det+scope.5``) — graf odwołań §/ust./pkt/lit. i rysunku planu w trybie blokowym.
Przegląd różnic względem poprzedniego zamrożenia: w trybie ``blocks`` każda strefa z sekcją dostała pole
``reference_check`` (liczniki i lista odwołań, ``reference-graph/1.0``) i nowa wersja parsera w evidence; tryb
``legacy`` nie zmienił się w ogóle. Żadna wartość liczbowa ani opisowa nie zniknęła, nie zmieniła się ani nie została dodana
(na tych dokumentach nie ma odwołań, które niosłyby wartości: wartości przez odwołanie pojawiają się w korpusie
ewaluacji i w planie „Stare Miasto”, nie tutaj).

2026-12-06, MP-16 (``mpzp-parser/3.3-det+scope.5``, ``quantity-lexicon/1.1``) — wysokość elewacji/attyki/kalenicy budynku
w leksykonie (oba tryby).
Przegląd różnic: zmieniły się wyłącznie ciągi wersji (parser, silnik ilości) — dokumenty migawki nie zawierają
nowych sformułowań; nowe wartości widać na ``mpzp_live`` (Legnica 1MW/1MN/1E, Czarny Bór 1MN).

2026-12-06, MP-12 (``mpzp-parser/3.3-det+scope.6``) — tabele macierzowe parametrów w trybie blokowym (PDF tekstowe):
wartości z komórek zamiast spłaszczonego tekstu tabeli. Przegląd różnic: tylko wersja trybu ``blocks`` — dokumenty
migawki nie mają tabel macierzowych.

2026-12-28, ``mpzp-parser/3.9-det`` — symbole różniące się tylko wielkością liter to różne strefy. Przegląd różnic:
tylko wersja parsera — dokumenty migawki nie mają takich symboli.

2026-12-29, ``mpzp-parser/3.10-det`` — tiret ``᠆``, przedział przełamany po łączniku i listy z powtórzonym przyimkiem.
Przegląd różnic: tylko wersja parsera — dokumenty migawki nie mają takich zapisów.

2026-12-30, ``mpzp-parser/3.11-det`` — ``legacy`` czyta segmenty w kolejności dokumentu od początku § i nowa kalibracja.
Przegląd różnic: wersja parsera, pewność i skrót kalibracji; pasmo kątów dachu 230_U (Bielsko-Biała) ``low`` → ``high``.

2026-12-30, ``mpzp-parser/3.12-det`` — kąt zakazanego dachu i symbole jednoliterowe. Przegląd różnic: tylko wersja parsera.

``mpzp-parser/3.13-det`` — strefa tylko jako punkt odniesienia i nowa kalibracja. Przegląd różnic: wersja parsera,
pewność i skrót kalibracji; dwie wartości ``blocks`` z Łodzi ``low`` → ``high``.

``mpzp-parser/3.14-det`` — symbole jednoliterowe tylko w zapisie adresującym teren. Przegląd różnic: tylko wersja parsera.

``mpzp-parser/3.15-det`` — kilka stref w zdaniu, śródtytuł na końcu §, dalsze rodzaje dachu. Przegląd różnic: tylko
wersja parsera.

``mpzp-parser/3.16-det`` (``scope.7``) — wiersze „wartość → lista stref” w ``blocks``. Przegląd różnic: tylko wersja parsera.

``mpzp-parser/3.17-det`` (``scope.8``) — przepisy ogólne planu jako osobne pole ``general_provisions`` wyniku. Przegląd
różnic: wersja parsera i nowe pole (w ``legacy`` zawsze puste); strefy bez zmian.

``mpzp-parser/3.18-det`` (``scope.9``) — pole ``parking_for`` i dalsze zapisy norm parkingowych w przepisach ogólnych.
Przegląd różnic: wersja parsera oraz ``parking_for`` i nowe pozycje w ``general_provisions``; strefy bez zmian.

``mpzp-parser/3.18-det`` (``scope.9``) — symbol bez jednej kropki, wiersze z opisem terenów, ustęp dla całego „§”
w ``blocks``. Przegląd różnic: wersja parsera oraz jedna dodana wartość w ``blocks`` — Kraków Morelowa, MN.1,
minimalna powierzchnia działki 800 m² z warunkiem (przez nią strefa w API ma ``manual_review_required``).

``mpzp-parser/3.20-det`` (``scope.11``) — jednostka normy parkingowej i warunki z kontekstu wartości w ``blocks``.
Przegląd różnic: wersja parsera i jednostka normy parkingowej w ``blocks`` dla dokumentu z Torunia
(``miejsca/lokal`` → ``miejsca/100 m2``, „3 miejsca na 100 m² powierzchni użytkowej”).

``mpzp-parser/3.21-det`` (``scope.12``) — pola ``share_of`` i ``alternative_group`` oraz nowe pozycje w
``general_provisions``. Przegląd różnic: wersja parsera i nowe pola; strefy bez zmian.

    python3 scripts/freeze_mpzp_parser_modes.py          # zapis
    python3 scripts/freeze_mpzp_parser_modes.py --check  # porównanie (kod 1 przy różnicy)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.schemas.source import SourceMetadata  # noqa: E402
from app.services.mpzp_parser import parse_mpzp_document  # noqa: E402
from app.services.mpzp_zones import map_parser_zone_to_analyze_response  # noqa: E402
from tests.test_mpzp_parser_regression import (  # noqa: E402
    FIXTURE_DIRS,
    _build_document_blob,
    _build_extraction,
    _load_json,
)

OUTPUT = BACKEND / "tests" / "fixtures" / "mpzp_parser_modes" / "frozen_parse_results.json"
FIXED_SOURCE = SourceMetadata(
    source_name="MPZP_BIP",
    source_url="https://bip.example.test/uchwala.pdf",
    fetched_at=datetime(2026, 10, 5, tzinfo=timezone.utc),
    confidence=0.9,
    manual_review_required=False,
)


async def parse_fixture(fixture_dir: Path, scope_mode: str, **options: Any) -> dict[str, Any]:
    extraction, source = _build_extraction(fixture_dir)
    symbols = _load_json(fixture_dir / "expected.json")["zone_symbols_to_test"]
    with patch("app.services.mpzp_parser.extract_document_text", new=AsyncMock(return_value=extraction)):
        result = await parse_mpzp_document(_build_document_blob(source), list(symbols), scope_mode=scope_mode, **options)
    zones = [
        map_parser_zone_to_analyze_response(zone, 1000.0, FIXED_SOURCE)[0].model_dump(mode="json")
        for zone in result.zones
    ]
    return {"parse_result": result.model_dump(mode="json"), "api_zones": zones}


async def build(**options: Any) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for fixture_dir in FIXTURE_DIRS:
        for scope_mode in ("legacy", "blocks"):
            output[f"{fixture_dir.name}:{scope_mode}"] = await parse_fixture(fixture_dir, scope_mode, **options)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    payload = json.dumps(asyncio.run(build()), ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if args.check:
        same = OUTPUT.is_file() and OUTPUT.read_text(encoding="utf-8") == payload
        print("frozen parse results: " + ("up to date" if same else "DIFFERENT"))
        return 0 if same else 1
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(payload, encoding="utf-8")
    print(f"written {OUTPUT.relative_to(BACKEND)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
