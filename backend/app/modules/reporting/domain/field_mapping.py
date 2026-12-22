"""Mapowanie pól ``AnalyzeResponse`` na elementy raportu PDF (BK-501).

Każde pole kontraktu API ma tu jednoznaczny odpowiednik (sekcja + element
raportu + rodzaj ustalenia) albo jawne uzasadnienie pominięcia. Test
``tests/test_report_field_mapping.py`` przechodzi po drzewie modelu Pydantic i
wymaga, aby każda ścieżka liścia pasowała do dokładnie jednego pierwszego
wzorca, a każdy wzorzec był użyty — nowe pole API bez decyzji o raporcie
zatrzymuje CI.

Wzorce: ``[]`` oznacza element listy, ``*`` dowolny ciąg znaków (także kropki).
Pierwszy pasujący wzorzec wygrywa, więc wpisy szczegółowe poprzedzają ogólne.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Final, Literal

MappingKind = Literal["source_fact", "computed", "approximation", "manual", "metadata", "model_reading"]

MAPPING_KIND_LABELS: Final[dict[str, str]] = {
    "source_fact": "fakt źródłowy",
    "computed": "wynik obliczenia",
    "approximation": "przybliżenie",
    "manual": "dane ręczne",
    "metadata": "metadane",
    "model_reading": "odczyt automatyczny",
}


@dataclass(frozen=True)
class FieldMapping:
    pattern: str
    section: str
    element: str
    kind: MappingKind
    omitted_reason: str | None = None

    @property
    def omitted(self) -> bool:
        return self.omitted_reason is not None


def _m(pattern: str, section: str, element: str, kind: MappingKind) -> FieldMapping:
    return FieldMapping(pattern, section, element, kind)


def _omit(pattern: str, section: str, reason: str, kind: MappingKind = "metadata") -> FieldMapping:
    return FieldMapping(pattern, section, "pominięte", kind, omitted_reason=reason)


_SOURCES_TABLE = "Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie)"

FIELD_MAPPINGS: Final[tuple[FieldMapping, ...]] = (
    # --- 1. Identyfikacja i geometria ---------------------------------------
    _m("analysis_id", "parcel", "Tabela 1.1 — identyfikator analizy", "metadata"),
    _m("status", "parcel", "Tabela 1.1 — status analizy; macierz 8.1", "metadata"),
    _m("analyzed_at", "parcel", "Tabela 1.1 — data analizy (stan danych)", "metadata"),
    _m("parcel.parcel_identifier", "parcel", "Tabela 1.1 — identyfikator działki", "source_fact"),
    _m("parcel.geometry_geojson", "parcel",
       "Mapa 1 — obrys działki zamrożony w EPSG:2180 (snapshot mapy)", "source_fact"),
    _m("parcel.metrics.*", "parcel",
       "Tabela 1.2 — pole [m², ha], obwód [m], długość i szerokość minimalnego prostokąta obrysu [m], współczynnik "
       "kształtu 4·π·P/O², poprawność i naprawa geometrii", "computed"),
    # AU-210: numerowana tabela wierzchołków obrysu (Tabela 1.3); w PDF pierwsze wiersze, pełna lista w plikach do pobrania.
    _m("parcel.boundary.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _m("parcel.boundary.points[].*", "parcel",
       "Tabela 1.3 — numer, część, kontur, współrzędne EPSG:2180 i WGS84, długość odcinka [m] (pełna lista: CSV/TXT/GPX/KML/"
       "GeoJSON i katalog exports/ pakietu audytowego)", "computed"),
    _m("parcel.boundary.*", "parcel",
       "Tabela 1.3 — liczba wierzchołków i pierścieni, stan geometrii, źródło i adnotacja o pochodzeniu wierzchołków",
       "metadata"),
    # AU-211: skład terenu z kilku działek albo wielokąta (Tabela 1.4).
    _m("area_composition.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _m("area_composition.parts[].geometry_geojson", "parcel",
       "Tabela 1.4 — pole i obwód części wynikają z tego obrysu; sam obrys jest w warstwie layers/area_parts.geojson "
       "pakietu audytowego (mapa 1 pokazuje obrys sumy)", "computed"),
    _m("area_composition.parts[].mpzp.*", "parcel",
       "Tabela 1.4 — udział stref MPZP w części (pole przecięcia w EPSG:2180, stan rozbicia)", "computed"),
    _m("area_composition.parts[].pog.*", "parcel",
       "Tabela 1.4 — udział stref POG w części (pole przecięcia w EPSG:2180, stan rozbicia)", "computed"),
    _m("area_composition.parts[].*", "parcel",
       "Tabela 1.4 — działka składowa: identyfikator, TERYT, pole, obwód, udział w sumie pól, źródło", "computed"),
    _m("area_composition.limits.*", "parcel", "Tabela 1.4 — obowiązujące limity (działki, hektary, wierzchołki)",
       "metadata"),
    _m("area_composition.*", "parcel",
       "Tabela 1.4 — rodzaj terenu, nazwa, pole sumy i nakładanie, liczba płatów, klucz SHA-256 geometrii, uwagi",
       "computed"),
    _m("parcel.buildable_area_geojson", "parcel",
       "Mapa 1 — obszar po technicznym odsunięciu od granic", "approximation"),
    _m("parcel.source.*", "sources", f"Tabela 1.1 — źródło geometrii; {_SOURCES_TABLE}", "source_fact"),
    _m("buildable_area_sqm", "parcel", "Tabela 1.2 — szacowany obszar zabudowy [m²]", "approximation"),
    # AU-212: nieosobowe dane ewidencyjne (Tabela 1.5). Modele nie mają pól osobowych (test własności po schemacie).
    _m("egib.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _m("egib.source.*", "sources", f"Tabela 1.5 — źródło EGiB; {_SOURCES_TABLE}", "source_fact"),
    _m("egib.parcels[].area_difference_sqm", "parcel",
       "Tabela 1.5 — różnica między polem geometrii a powierzchnią urzędową [m²]", "computed"),
    _m("egib.parcels[].geometric_area_sqm", "parcel", "Tabela 1.5 — pole geometrii ULDK do porównania [m²]", "computed"),
    _m("egib.parcels[].*", "parcel",
       "Tabela 1.5 — status działki, powierzchnia urzędowa, użytki i klasy gleby ze źródła (oryginał i rozbicie na człony)",
       "source_fact"),
    _m("egib.personal_data_policy", "parcel", "Nota pod tabelą 1.5 — zakres pobieranych atrybutów", "metadata"),
    _m("egib.interpretation_note", "parcel", "Nota pod tabelą 1.5 — znaczenie danych ewidencyjnych", "metadata"),
    _m("egib.*", "parcel", "Tabela 1.5 — status sekcji, kod powodu i ostrzeżenia; macierz 8.1", "metadata"),
    # BK-802: kontekst rynku (Tabela 1.6). Modele nie mają pól osobowych ani wyceny (test własności po schemacie).
    _m("market.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _m("market.source.*", "sources", f"Tabela 1.6 — źródło rynku (RCN); {_SOURCES_TABLE}", "source_fact"),
    _m("market.query.*", "parcel", "Tabela 1.6 — jawne parametry zapytania: promień, okno czasu, rodzaj, waluta i jednostka", "metadata"),
    _m("market.groups[].statistics.*", "parcel", "Tabela 1.6 — mediana, kwartyle i zakres cen jednostkowych [PLN/m²]", "computed"),
    _m("market.groups[].*", "parcel", "Tabela 1.6 — liczności, okres obserwacji, wykluczenia i powód ukrycia statystyk", "computed"),
    _m("market.area_unit", "parcel", "Tabela 1.6 — jedna jednostka powierzchni wyniku: m²", "metadata"),
    _m("market.source_area_units", "parcel",
       "Tabela 1.6 — jednostka powierzchni gruntu w odpowiedzi usługi (ha/m2) — ślad pochodzenia przed przeliczeniem na m²", "metadata"),
    _m("market.personal_data_policy", "parcel", "Nota pod tabelą 1.6 — zakres pobieranych atrybutów", "metadata"),
    _m("market.interpretation_note", "parcel", "Nota pod tabelą 1.6 — to statystyka próby, nie wycena", "metadata"),
    _m("market.*", "parcel", "Tabela 1.6 — status sekcji, kod powodu, liczności surowe i ostrzeżenia", "metadata"),
    # BK-803: dostępność (Tabela 1.7) i BK-804: pozwolenia (Tabela 1.8) — domyślnie research/unavailable.
    _m("accessibility.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _m("accessibility.source.*", "sources", f"Tabela 1.7 — źródło dostępności; {_SOURCES_TABLE}", "source_fact"),
    _m("accessibility.modes[].*", "parcel", "Tabela 1.7 — izochrony, trasy do punktów usług i założenia per tryb", "approximation"),
    _m("accessibility.interpretation_note", "parcel", "Nota pod tabelą 1.7 — czas trasy nie jest odległością w linii prostej", "metadata"),
    _m("accessibility.*", "parcel", "Tabela 1.7 — status, wersje silnika/sieci/profilu, progi i ostrzeżenia", "metadata"),
    _m("permits.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _m("permits.source.*", "sources", f"Tabela 1.8 — źródło pozwoleń; {_SOURCES_TABLE}", "source_fact"),
    _m("permits.items[].*", "parcel", "Tabela 1.8 — dokumenty: rodzaj, status, data, metoda dopasowania i pewność", "source_fact"),
    _m("permits.interpretation_note", "parcel", "Nota pod tabelą 1.8 — znaczenie informacji o pozwoleniach", "metadata"),
    _m("permits.*", "parcel", "Tabela 1.8 — status, link urzędowy, ograniczenia i ostrzeżenia", "metadata"),
    # BK-805: dodatkowe uwarunkowania (Tabela 1.9) — macierz ośmiu klas, klasy research bez wartości.
    _m("additional_constraints.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _m("additional_constraints.categories[].source.*", "sources", f"Tabela 1.9 — źródło klasy; {_SOURCES_TABLE}", "source_fact"),
    _m("additional_constraints.categories[].hydrogeology[].*", "parcel",
       "Tabela 1.9 — przecięcie z GZWP: numer, nazwa, ranga, stan i rok udokumentowania, powierzchnia i udział", "computed"),
    _m("additional_constraints.categories[].forest.*", "parcel", "Tabela 1.9 — las na działce i odległość do lasu (z sekcji pokrycia terenu)", "computed"),
    _m("additional_constraints.categories[].sunlight.*", "parcel",
       "Tabela 1.9 — model nasłonecznienia: długość dnia, wysokość Słońca, współczynnik nachylenia i założenia", "approximation"),
    _m("additional_constraints.categories[].*", "parcel",
       "Tabela 1.9 — status klasy, źródło, jednostka, skala/czas, kontrakt, licencja i ograniczenia z macierzy", "metadata"),
    _m("additional_constraints.interpretation_note", "parcel", "Nota pod tabelą 1.9 — znaczenie dodatkowych uwarunkowań", "metadata"),
    _m("additional_constraints.*", "parcel", "Tabela 1.9 — wersja macierzy i ostrzeżenia sekcji", "metadata"),
    # --- 3. MPZP -------------------------------------------------------------
    _m("mpzp_zones[].intersection_geojson", "mpzp",
       "Mapa 3 — przecięcia stref MPZP (zamrożone w EPSG:2180)", "computed"),
    _m("mpzp_zones[].intersection_area_sqm", "mpzp", "Tabela 3.1 — pole przecięcia [m²]", "computed"),
    _m("mpzp_zones[].intersection_pct", "mpzp", "Tabela 3.1 — udział w działce [%]", "computed"),
    _m("mpzp_zones[].touches_boundary", "mpzp", "Tabela 3.1 — oznaczenie „tylko styk granicy”", "computed"),
    _m("mpzp_zones[].is_dominant", "mpzp",
       "Tabela 3.1 — oznaczenie „największy udział” (pole pomocnicze)", "computed"),
    _m("mpzp_zones[].assignment_method", "mpzp", "Tabela 3.1 — sposób przypisania strefy", "metadata"),
    _m("mpzp_zones[].manual_review_required", "quality",
       "Tabela 3.1 — plakietka weryfikacji; macierz 8.1", "metadata"),
    _m("mpzp_zones[].manual_selection.*", "mpzp",
       "Tabela 3.4 — decyzja użytkownika i przypięty dokument (tryb ręczny)", "manual"),
    # PV3-18: pola obecne wyłącznie dla wartości z modelu językowego (kandydat ``ai_candidate``); wartość
    # deterministyczna ich nie ma i nie jest tak oznaczana.
    _m("mpzp_zones[].parameters[].review_status", "mpzp",
       "Tabele 3.2 i 3.3 — znacznik odczytu automatycznego i status kandydata (tylko wartości z modelu)",
       "model_reading"),
    _m("mpzp_zones[].parameters[].model_id", "mpzp",
       "Tabela 3.3 — provenance odczytu automatycznego: model", "model_reading"),
    _m("mpzp_zones[].parameters[].prompt_version", "mpzp",
       "Tabela 3.3 — provenance odczytu automatycznego: wersja instrukcji", "model_reading"),
    _m("mpzp_zones[].parameters[].response_sha256", "mpzp",
       "Tabela 3.3 — provenance odczytu automatycznego: skrót (SHA-256) odpowiedzi modelu", "model_reading"),
    # MP-03 (ADR-035): stan par (strefa, parametr) i ustalenia opisowe — powód braku w Tabeli 3.2, ustalenia w Tabeli 3.2/3.3.
    _m("mpzp_zones[].contract_version", "mpzp", "Tabela 3.2 — nota o wersji kontraktu stanu parametrów", "metadata"),
    _m("mpzp_zones[].parameter_statuses[].values[].index_ref.*", "mpzp",
       "Tabele 3.2 i 3.3 — ten sam odczyt z indeksu co w evidence (parameter_index): etykieta przeglądu, data odczytu, wersja aktu",
       "source_fact"),
    _m("mpzp_zones[].parameter_statuses[].values[].via_reference.*", "mpzp",
       "Tabele 3.2 i 3.3 — ten sam ślad odwołania co w evidence (parameter_index): znacznik „z § …” i oba cytaty",
       "source_fact"),
    _m("mpzp_zones[].parameter_statuses[].values[].*", "mpzp",
       "Tabela 3.2 — wartości z warunkami; Tabela 3.3 — cytat i strona w evidence", "source_fact"),
    _m("mpzp_zones[].parameter_statuses[].*", "mpzp",
       "Tabela 3.2 — status („podano w uchwale”, „do sprawdzenia na rysunku planu”, …), kod powodu, powód i cytat odwołania "
       "pod pustym polem parametru; parametr bez pola płaskiego (np. linia zabudowy) ma własny wiersz", "source_fact"),
    _m("mpzp_zones[].descriptive_provisions[].index_ref.*", "mpzp",
       "Tabele 3.2 i 3.3 — ten sam odczyt z indeksu co w evidence ustalenia opisowego (parameter_index)", "source_fact"),
    _m("mpzp_zones[].descriptive_provisions[].*", "mpzp",
       "Tabela 3.2 — wiersze „Ustalenie opisowe uchwały” z odsyłaczem [E#] do cytatu w Tabeli 3.3", "source_fact"),
    _m("mpzp_zones[].parameters[].index_ref.*", "mpzp",
       "Tabela 3.2 — etykieta przeglądu („odczyt automatyczny”, „wymaga przeglądu”, „sprawdzone”) i „niezweryfikowana od …”; "
       "Tabela 3.3 — data odczytu dokumentu, wersja aktu i wartość w indeksie, SHA-256 dokumentu, objaśnienie etykiet",
       "source_fact"),
    _m("mpzp_zones[].parameters[].via_reference.*", "mpzp",
       "Tabela 3.2 — znacznik „z § …” przy wartości; Tabela 3.3 — miejsce odwołania i miejsce docelowe, oba cytaty ze "
       "stronami", "source_fact"),
    _m("mpzp_zones[].parameters[].*", "mpzp",
       "Tabela 3.3 — evidence parametrów (odsyłacze [E#]: strona, segment, SHA-256)", "source_fact"),
    _m("mpzp_zones[].source.*", "sources", f"Tabela 3.1 — kolumna „źródło”; {_SOURCES_TABLE}", "source_fact"),
    _m("mpzp_zones[].*", "mpzp",
       "Tabela 3.1 (symbol, ID, akt, wersja, wydanie) i Tabela 3.2 (przeznaczenie, parametry z jednostkami)",
       "source_fact"),
    _m("manual_zone_required", "mpzp", "Tabela 3.4 — analiza wstrzymana do podania symbolu; macierz 8.1",
       "metadata"),
    _omit("manual_zone_context.document.preview_path", "mpzp",
          "ścieżka endpointu podglądu dokumentu dla UI — w PDF nieaktywna; dokument opisuje SHA-256"),
    _omit("manual_zone_context.raster_preview_source_key", "mpzp",
          "klucz źródła podglądu rastrowego UI — WMS nie jest renderowany w PDF (BK-503)"),
    _omit("manual_zone_context.symbol_max_length", "mpzp", "reguła walidacji formularza UI"),
    _omit("manual_zone_context.symbol_allowed_pattern", "mpzp", "reguła walidacji formularza UI"),
    _m("manual_zone_context.*", "mpzp",
       "Tabela 3.4 — plan, kandydaci, status i SHA-256 przypiętego dokumentu, komunikat", "manual"),
    # AU-101: akty MPZP z Rejestru Urbanistycznego i KIMPZP (Tabela 3.6, Mapa 3a); AU-103: stan ustalenia MPZP
    # (ramka na początku sekcji 3 i Tabela 3.7).
    _m("mpzp_acts[].intersection_geojson", "mpzp",
       "Mapa 3a — część działki objęta aktem (zamrożona w EPSG:2180)", "computed"),
    _m("mpzp_acts[].boundary_geojson", "mpzp",
       "Mapa 3a — granica aktu w oknie wokół działki (linia przerywana)", "source_fact"),
    _m("mpzp_acts[].intersection_area_sqm", "mpzp",
       "Tabela 3.6 — pole części działki objętej aktem [m²]", "computed"),
    _m("mpzp_acts[].intersection_pct", "mpzp", "Tabela 3.6 — udział działki objęty aktem [%]", "computed"),
    _m("mpzp_acts[].precedence", "mpzp",
       "Tabela 3.6 — pierwszeństwo informacyjne (reguła mpzp-act-precedence)", "computed"),
    _m("mpzp_acts[].manual_review_required", "quality",
       "Tabela 3.6 — plakietka „wymaga weryfikacji”; macierz 8.1", "metadata"),
    _m("mpzp_acts[].amendments[].*", "mpzp",
       "Tabela 3.6 — zmiany aktu (numer, data, nazwa, link do tekstu zmiany)", "source_fact"),
    _m("mpzp_acts[].document_channel", "mpzp",
       "Tabela 3.6 — wiersz „Adres tekstu: <kanał>” przy adresie dokumentu aktu (Rejestr Urbanistyczny / KIMPZP)",
       "source_fact"),
    _m("mpzp_acts[].*", "mpzp",
       "Tabela 3.6 — akt MPZP: numer, tytuł, daty, status prawny, dokument, legenda, rysunek, źródła, kody powodów",
       "source_fact"),
    _m("mpzp_status.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _m("mpzp_status.source.*", "sources", f"Tabela 3.7 — źródło rozstrzygające stan; {_SOURCES_TABLE}", "source_fact"),
    _m("mpzp_status.channels[].source.*", "sources", f"Tabela 3.7 — źródło kanału; {_SOURCES_TABLE}", "source_fact"),
    _m("mpzp_status.channels[].*", "mpzp",
       "Tabela 3.7 — stan kanału KIMPZP / Rejestru Urbanistycznego, liczba aktów i kody powodów", "source_fact"),
    _m("mpzp_status.rejected_acts[].*", "mpzp",
       "Tabela 3.7 — akty odrzucone z diagnostyką (powód, odległość od działki)", "computed"),
    _m("mpzp_status.document_selection.document_url", "mpzp",
       "Tabela 3.8 — adres tekstu uchwały wybranego aktu", "source_fact"),
    _m("mpzp_status.document_selection.document_channel", "mpzp",
       "Tabela 3.8 — „Źródło adresu tekstu” (Rejestr Urbanistyczny / KIMPZP)", "source_fact"),
    _m("mpzp_status.document_selection.zone_symbols[]", "mpzp",
       "Tabela 3.8 — „Symbole stref” (albo „nie ustalono”, gdy uchwała jest znana, a symbolu brak)", "source_fact"),
    _m("mpzp_status.document_selection.zone_symbols_channel", "mpzp",
       "Tabela 3.8 — kanał symboli stref w nawiasie przy symbolach", "source_fact"),
    _m("mpzp_status.document_selection.*", "mpzp",
       "Tabela 3.8 — wybór dokumentu uchwały: wynik i komunikat (ten sam tekst co w interfejsie), akt z tekstem "
       "właściwym, stan na dzień, reguła i kody powodu, łańcuch aktów (plan, zmiany, uchylenia) ze stanem na dzień "
       "analizy i uwagą „MPZP_ACT_TEXT_MAY_BE_AMENDED”", "computed"),
    _m("mpzp_status.*", "mpzp",
       "Ramka „Stan ustalenia MPZP” na początku sekcji 3 (stan, etykieta, komunikat, kod powodu) i Tabela 3.7 "
       "(zgodność kanałów, wersja reguły pierwszeństwa)",
       "metadata"),
    _m("mpzp_discovery.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _m("mpzp_discovery.source.*", "sources", f"Tabela 3.5 — wiersz „Źródło”; {_SOURCES_TABLE}", "source_fact"),
    _m("mpzp_discovery.acts[].amendments[].*", "mpzp",
       "Tabela 3.5 — kolumna „Dokumenty i zmiany” (rodzaj, numer, daty, nazwa, opis, linki zmiany)",
       "source_fact"),
    _m("mpzp_discovery.acts[].*", "mpzp",
       "Tabela 3.5 — akty wskazane przez KIMPZP: uchwała, nazwa, status, daty, linki tekstu/legendy/BIP, "
       "format odpowiedzi gminnej",
       "source_fact"),
    _m("mpzp_discovery.*", "mpzp",
       "Tabela 3.5 — status źródła z kodami, akt użyty w analizie albo flaga wielu aktów, punkty "
       "próbki i kandydaci symboli; charakter discovery opisuje nota pod tabelą",
       "metadata"),
    # --- 4. POG + OUZ/OZS/OSDIS ---------------------------------------------
    _m("pog.schema_version", "sources", "Tabela 9.3 — wersje kontraktów snapshotu", "metadata"),
    _omit("pog.status", "pog",
          "historyczny alias statusu (ADR-002) — raport pokazuje kanoniczne legal_status"),
    _omit("pog.raw_attributes", "pog",
          "surowe atrybuty rekordu źródłowego bez normalizacji — nie są ustaleniem; "
          "dostępne w API, a w pakiecie audytowym (BK-505) tylko gdy katalog źródeł "
          "zezwala na redystrybucję surowych danych"),
    _m("pog.legal_status_evidence.*", "pog", "Tabela 4.1 — podstawa statusu prawnego", "source_fact"),
    _m("pog.coverage_evidence.*", "pog", "Tabela 4.1 — podstawa zakresu danych", "source_fact"),
    _m("pog.act.metadata.metadata_url_verified", "pog",
       "Tabela 4.7 — decyduje o klikalności odnośnika (tylko zweryfikowany HTTPS)", "metadata"),
    _omit("pog.act.metadata.references[]", "pog",
          "lista technicznych odnośników rekordu CSW — pakiet audytowy (BK-505); "
          "raport pokazuje identyfikator i SHA-256 rekordu"),
    _m("pog.act.metadata.*", "pog", "Tabela 4.7 — rekord metadanych CSW (ID, daty, SHA-256)", "source_fact"),
    _m("pog.act.formal_documents[].link_verified", "pog",
       "Tabela 4.8 — decyduje o klikalności odnośnika", "metadata"),
    _m("pog.act.formal_documents[].*", "pog", "Tabela 4.8 — dokumenty formalne aktu", "source_fact"),
    _m("pog.act.*_verified", "pog", "Tabela 4.7 — decyduje o klikalności odnośnika", "metadata"),
    _m("pog.act.*", "pog", "Tabela 4.7 — provenance aktu (ID, wersja, publikacja, wydanie, SHA-256)",
       "source_fact"),
    _m("pog.zones[].geometry_geojson", "pog", "Mapa 4 — strefy w wybranym trybie tematycznym", "computed"),
    _m("pog.zones[].area_sqm", "pog", "Tabela 4.2 — pole przecięcia [m²]", "computed"),
    _m("pog.zones[].area_pct", "pog", "Tabela 4.2 — udział w działce [%]", "computed"),
    _m("pog.zones[].source.*", "sources", f"Tabela 4.2 — kolumna „źródło”; {_SOURCES_TABLE}", "source_fact"),
    _m("pog.zones[].gml_url_verified", "pog", "Tabela 4.2 — decyduje o klikalności odnośnika GML", "metadata"),
    _m("pog.zones[].primary_profile[].*", "pog", "Tabela 4.3 — profil podstawowy (kod, etykieta, słownik)",
       "source_fact"),
    _m("pog.zones[].additional_profiles[].*", "pog", "Tabela 4.3 — profile dodatkowe", "source_fact"),
    _m("pog.zones[].max_*", "pog", "Tabela 4.3 — parametry z jednostkami (bez uśredniania stref)",
       "source_fact"),
    _m("pog.zones[].min_*", "pog", "Tabela 4.3 — parametry z jednostkami (bez uśredniania stref)",
       "source_fact"),
    _m("pog.zones[].*", "pog", "Tabela 4.2 — strefa (ID, symbol, rodzaj, etykieta, wersja obiektu, GML)",
       "source_fact"),
    _m("pog.topological_slivers[].*", "pog",
       "Nota pod tabelą 4.2 — liczba, pole i udział pominiętych artefaktów styku sąsiednich stref (AU-110); okruchy nie są wierszami tabeli",
       "computed"),
    _m("pog.dominant_zone_id", "pog", "Tabela 4.2 — oznaczenie „największy udział” (pole pomocnicze)",
       "computed"),
    _m("pog.ouz[].geometry_geojson", "pog", "Mapa 4 — OUZ (wzór i obrys przerywany)", "computed"),
    _m("pog.ouz[].area_*", "pog", "Tabela 4.4 — OUZ: pole [m²] i udział [%]", "computed"),
    _m("pog.ouz[].touches_boundary", "pog", "Tabela 4.4 — OUZ: styk granicy", "computed"),
    _m("pog.ouz[].source.*", "sources", _SOURCES_TABLE, "source_fact"),
    _m("pog.ouz[].*", "pog", "Tabela 4.4 — OUZ: ID, symbol, etykieta, wersja obiektu", "source_fact"),
    _m("pog.downtown_areas[].geometry_geojson", "pog", "Mapa 4 — OZS (wzór i obrys kropkowany)", "computed"),
    _m("pog.downtown_areas[].area_*", "pog", "Tabela 4.5 — OZS: pole [m²] i udział [%]", "computed"),
    _m("pog.downtown_areas[].touches_boundary", "pog", "Tabela 4.5 — OZS: styk granicy", "computed"),
    _m("pog.downtown_areas[].source.*", "sources", _SOURCES_TABLE, "source_fact"),
    _m("pog.downtown_areas[].*", "pog", "Tabela 4.5 — OZS: ID, symbol, etykieta, wersja obiektu",
       "source_fact"),
    _m("pog.social_infrastructure_standard_areas[].geometry_geojson", "pog",
       "Mapa 4 — OSDIS (wzór i obrys kreska-kropka)", "computed"),
    _m("pog.social_infrastructure_standard_areas[].area_*", "pog",
       "Tabela 4.6 — OSDIS: pole [m²] i udział [%]", "computed"),
    _m("pog.social_infrastructure_standard_areas[].touches_boundary", "pog",
       "Tabela 4.6 — OSDIS: styk granicy", "computed"),
    _m("pog.social_infrastructure_standard_areas[].source.*", "sources", _SOURCES_TABLE, "source_fact"),
    _m("pog.social_infrastructure_standard_areas[].*", "pog",
       "Tabela 4.6 — OSDIS: ID, symbol, etykieta, wersja obiektu", "source_fact"),
    _m("pog.in_ouz", "pog", "Tabela 4.4 — decyzja „działka w OUZ” wg jawnych progów", "computed"),
    _m("pog.ouz_intersection_*", "pog", "Tabela 4.4 — łączne pole [m²] i udział [%] OUZ", "computed"),
    _m("pog.touches_ouz_boundary", "pog", "Tabela 4.4 — styk z granicą OUZ", "computed"),
    _m("pog.in_downtown_area", "pog", "Tabela 4.5 — decyzja „działka w OZS”", "computed"),
    _m("pog.area_ratio", "pog", "Tabela 4.1 — udział strefy dominującej (pole zgodności v1)", "computed"),
    _m("pog.planning_zone", "pog", "Tabela 4.1 — strefa dominująca (pole zgodności v1)", "source_fact"),
    _m("pog.zone_type", "pog", "Tabela 4.1 — strefa dominująca (pole zgodności v1)", "source_fact"),
    _m("pog.manual_review_required", "quality", "Tabela 4.1 — plakietka weryfikacji; macierz 8.1",
       "metadata"),
    _m("pog.compatibility_assessment.schema_version", "sources", "Tabela 9.3 — wersje kontraktów",
       "metadata"),
    _m("pog.compatibility_assessment.*", "pog",
       "Tabela 4.9 — relacja MPZP–POG: wynik, reguła, stan prawny, pary stref, źródła (analiza informacyjna)",
       "computed"),
    _m("pog.presentation_style.*", "pog", "Mapa 4 — legenda i wersja stylu POG (zamrożone)", "metadata"),
    _m("pog.source.*", "sources", f"Tabela 4.1 — pewność; {_SOURCES_TABLE}", "source_fact"),
    _m("pog.*", "pog", "Tabela 4.1 — status prawny, zakres danych, aktualność, uchwała", "source_fact"),
    # --- 5. Środowisko -------------------------------------------------------
    _m("risks[].geometry_geojson", "environment", "Mapa 5 — obiekty ISOK/GDOŚ (zamrożone, przycięte do kadru)",
       "source_fact"),
    _m("risks[].intersection_*", "environment", "Tabele 5.1/5.2 — pole [m²] i udział [%] przecięcia",
       "computed"),
    _m("risks[].touches_boundary", "environment", "Tabele 5.1/5.2 — styk granicy", "computed"),
    _m("risks[].distance_m", "environment",
       "Tabele 5.1/5.2 — odległość od poligonu działki w EPSG:2180", "computed"),
    _m("risks[].proximity_status", "environment",
       "Tabele 5.1/5.2 — przecięcie albo najbliższy obiekt w promieniu", "computed"),
    _m("risks[].description", "environment",
       "Tabele 5.1/5.2 — opis prezentacyjny (pochodny z pól strukturalnych)", "metadata"),
    _m("risks[].source.*", "sources", _SOURCES_TABLE, "source_fact"),
    _m("risks[].*", "environment",
       "Tabele 5.1/5.2 — klasa, okres powtarzalności, poziom, forma ochrony, nazwa, ID, ostrzeżenia",
       "source_fact"),
    _m("risk_sections[].schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _m("risk_sections[].source.*", "sources", f"Tabela 5.x — źródło sekcji; {_SOURCES_TABLE}",
       "source_fact"),
    _m("risk_sections[].union_*", "environment", "Tabela 5.x — łączne pokrycie (suma mnogościowa)",
       "computed"),
    _m("risk_sections[].proximities[].*", "environment",
       "Tabela 5.x — wynik per klasa Q10/Q100/Q500 albo warstwa GDOŚ: status, odległość i promień",
       "computed"),
    _m("risk_sections[].nearest_distance_m", "environment",
       "Tabela 5.x — najmniejsza odległość od poligonu działki w sekcji", "computed"),
    _m("risk_sections[].preliminary_assessment.*", "environment",
       "Nota Tabeli 5.1 — stan kontraktu wstępnej oceny WORP; bez wyliczania przed potwierdzeniem",
       "metadata"),
    _m("risk_sections[].*", "environment",
       "Tabela 5.x — status sekcji, relacja, liczność obiektów, powód, ostrzeżenia; macierz 8.1",
       "computed"),
    # --- 6. Teren ------------------------------------------------------------
    _m("terrain.elevation_method", "terrain", "Tabela 6.1 — nadrzędny produkt wysokościowy WCS lub usługa zastępcza", "metadata"),
    _m("terrain.elevation_note", "terrain", "Nota tabeli 6.1 — siatka, produkty i układy wysokości", "metadata"),
    _m("terrain.crosscheck.*", "terrain", "Kontrola krzyżowa w snapshocie; ostrzeżenie NMT_CROSSCHECK_DIFF powyżej 0,5 m; jeden zakres w tabeli 6.1", "metadata"),
    _m("terrain.schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _m("terrain.relief.schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _omit("terrain.relief.profile.line_geojson", "terrain",
          "linia profilu opisana współrzędnymi początku i końca w EPSG:2180 (Tabela 6.4)"),
    _m("terrain.source.*", "sources", f"Tabela 6.1 — źródło; {_SOURCES_TABLE}", "source_fact"),
    _m("terrain.relief.source.*", "sources", f"Tabela 6.5 — źródło rastra; {_SOURCES_TABLE}", "source_fact"),
    _m("terrain.relief.raster.*", "terrain", "Tabela 6.5 — okno rastra WCS, NoData, środowisko", "metadata"),
    _m("terrain.relief.profile.*", "terrain", "Tabela 6.4 i wykres — profil wysokościowy", "computed"),
    _m("terrain.relief.*", "terrain", "Tabele 6.2–6.3 — spadek, klasy nachylenia, ekspozycja", "computed"),
    _m("terrain.*", "terrain", "Tabela 6.1 — Hmin, Hmax, deniwelacja, siatka, status", "computed"),
    # --- 7. Droga i zabudowa sąsiednia z BDOT10k (Task 23.2–23.3) ----------------------------------------------
    _m("road_context.schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _omit("road_context.nearest.road_geojson", "infrastructure",
          "oś jezdni jest w warstwie layers/road_context.geojson pakietu audytowego; PDF podaje odległość w tabeli 7.3 "
          "(mapy raportu nie mają warstwy dróg)", "computed"),
    _omit("road_context.nearest.link_geojson", "infrastructure",
          "najkrótszy odcinek działka → oś jezdni jest w warstwie layers/road_context.geojson pakietu audytowego",
          "computed"),
    _m("road_context.nearest.distance_m", "infrastructure",
       "Tabela 7.3 — odległość od poligonu działki do osi jezdni [m] (EPSG:2180)", "computed"),
    _m("road_context.nearest.relation", "infrastructure",
       "Tabela 7.3 — relacja geometryczna (przecina, styka się, poza działką)", "computed"),
    _m("road_context.nearest.*", "infrastructure",
       "Tabela 7.3 — kategoria, klasa, numer, ulica, nawierzchnia, położenie ze źródła", "source_fact"),
    _m("road_context.source.*", "sources", f"Tabela 7.3 — przypis źródła; {_SOURCES_TABLE}", "source_fact"),
    _m("road_context.release.*", "infrastructure",
       "Tabela 7.3 — wydanie danych: powiat, stan danych, import, SHA-256 paczki", "metadata"),
    _m("road_context.interpretation_note", "infrastructure",
       "Uwaga interpretacyjna pod nagłówkiem „Transport i dostęp do drogi” i w sekcji 10", "metadata"),
    _m("road_context.*", "infrastructure",
       "Tabela 7.3 — status, promień i metadane wyszukiwania, liczba osi w kontakcie z działką", "computed"),
    _m("land_cover.schema_version", "sources", "Tabela 9.3 — wersja kontraktu pokrycia terenu", "metadata"),
    _m("land_cover.features_geojson[]", "environment", "Geometrie w mapie 5 i layers/land_cover.geojson w ZIP.", "computed"),
    _m("land_cover.forest.geometry_geojson", "environment", "Las w mapie 5 i layers/forest_context.geojson w ZIP.", "computed"),
    _m("land_cover.forest.buffers[].geometry_geojson", "environment", "Orientacyjne bufory w mapie 5 i layers/forest_context.geojson.", "approximation"),
    _m("land_cover.source.*", "sources", "Sekcja 5 — źródło BDOT10k i stan danych", "source_fact"),
    _m("land_cover.*", "environment", "Sekcja 5 — udziały na działce i w 200 m, las i bufory orientacyjne", "computed"),
    _m("neighbour_buildings.schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _omit("neighbour_buildings.buildings[].geometry_geojson", "infrastructure",
          "obrysy budynków są w warstwie layers/neighbour_buildings.geojson pakietu audytowego; PDF podaje tabelę 7.5 "
          "(mapy raportu nie mają warstwy budynków)", "source_fact"),
    _m("neighbour_buildings.buildings[].distance_m", "infrastructure",
       "Tabela 7.5 — odległość od działki do obrysu [m]", "computed"),
    _m("neighbour_buildings.buildings[].relation", "infrastructure", "Tabela 7.5 — położenie względem działki",
       "computed"),
    _m("neighbour_buildings.buildings[].overlap_with_parcel_sqm", "infrastructure",
       "Tabela 7.5 — pole części obrysu na działce (pośrednio: położenie)", "computed"),
    _m("neighbour_buildings.buildings[].*", "infrastructure",
       "Tabela 7.5 — funkcja, kondygnacje, pole obrysu, źródło geometrii i wersja ze źródła", "source_fact"),
    _m("neighbour_buildings.on_parcel.*", "infrastructure",
       "Tabela 7.4 — budynki na działce i pokrycie działki", "computed"),
    _m("neighbour_buildings.buffers[].*", "infrastructure",
       "Tabela 7.4 — liczba, pola, udział pierścienia, odległość i wielkość obrysów w buforach", "computed"),
    _m("neighbour_buildings.source.*", "sources", f"Tabela 7.4 — przypis źródła; {_SOURCES_TABLE}", "source_fact"),
    _m("neighbour_buildings.release.*", "infrastructure",
       "Tabela 7.4 — wydanie danych: powiat, stan danych, SHA-256 paczki", "metadata"),
    _m("neighbour_buildings.interpretation_note", "infrastructure",
       "Uwaga pod nagłówkiem „Zabudowa sąsiednia” i w sekcji 10", "metadata"),
    _m("neighbour_buildings.*", "infrastructure",
       "Tabele 7.4–7.5 — status, definicja pierścienia, bufory, pole działki i liczba kandydatów", "computed"),
    # --- 7. Linie energetyczne z BDOT10k (#391) ---------------------------------------------------------------
    _m("power_lines.schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _m("power_lines.lines[].geometry_geojson", "infrastructure",
       "Mapa 5 (oś linii w promieniu wyszukiwania) i layers/power_lines.geojson w ZIP", "source_fact"),
    _m("power_lines.lines[].distance_m", "infrastructure",
       "Tabela 7.7 — odległość od poligonu działki do osi linii [m] (EPSG:2180)", "computed"),
    _m("power_lines.lines[].relation", "infrastructure", "Tabela 7.7 — położenie osi względem działki", "computed"),
    _m("power_lines.lines[].indicative_strip_half_width_m", "infrastructure",
       "Tabela 7.7 — orientacyjna półszerokość pasa od osi dla klasy napięcia (przybliżenie, nie uzgodnienie z operatorem)",
       "approximation"),
    _m("power_lines.lines[].within_indicative_strip", "infrastructure",
       "Tabela 7.7 — czy działka leży w orientacyjnym pasie (przybliżenie)", "approximation"),
    _m("power_lines.lines[].*", "infrastructure",
       "Tabela 7.7 — klasa napięcia, rodzaj, kategoria istnienia, długość w promieniu i wersja ze źródła", "source_fact"),
    _m("power_lines.summary.*", "infrastructure",
       "Tabela 7.6 — liczba linii wg klasy, linie w kontakcie z działką, najbliższa odległość", "computed"),
    _m("power_lines.source.*", "sources", f"Tabela 7.6 — przypis źródła; {_SOURCES_TABLE}", "source_fact"),
    _m("power_lines.release.*", "infrastructure",
       "Sekcja 7 — wydanie danych: powiat, stan danych, SHA-256 paczki", "metadata"),
    _m("power_lines.interpretation_note", "infrastructure",
       "Uwaga pod nagłówkiem „Linie energetyczne” i w sekcji 10", "metadata"),
    _m("power_lines.nearest_substation.distance_m", "infrastructure",
       "Sekcja 7 — najbliższa podstacja BDOT10k: odległość zaokrąglona do 10 m, tolerancja ±10 m (dane topograficzne)", "approximation"),
    _m("power_lines.nearest_substation.*", "infrastructure",
       "Sekcja 7 — najbliższa podstacja: status, powód, promień szukania, rodzaj obiektu, zasięg i zastrzeżenie", "source_fact"),
    _m("power_lines.strip_disclaimer", "infrastructure", "Tabela 7.6 — zastrzeżenie do orientacyjnych pasów", "metadata"),
    _m("power_lines.*", "infrastructure",
       "Tabele 7.6–7.7 — status, promień i metadane wyszukiwania, pokrycie zasięgu", "computed"),
    # --- 5. Osuwiska i ruchy masowe z SOPO10k (#315) ----------------------------------------------------------
    _m("landslides.schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _m("landslides.items[].geometry_geojson", "environment",
       "Mapa 4 (strefy w promieniu wyszukiwania) i layers/landslides.geojson w ZIP (redystrybucja dozwolona — niekomercyjne użycie, ADR-064)", "source_fact"),
    _m("landslides.items[].distance_m", "environment",
       "Tabela 5.6 — odległość od obrysu działki do granicy strefy [m], tylko poza pasem ±10 m, zaokrąglona do 10 m (null w pasie)", "computed"),
    _m("landslides.items[].relation", "environment", "Tabela 5.6 — położenie strefy względem działki: pasmo tolerancji ±10 m (bez pola i udziału przecięcia)", "computed"),
    _m("landslides.items[].*", "environment", "Tabela 5.6 — rodzaj, klasa aktywności i numer osuwiska w SOPO", "source_fact"),
    _m("landslides.summary.*", "environment", "Tabela 5.5 — liczby stref wg klasy, w zasięgu/pasie ±10 m i najbliższe odległości (zaokrąglone do 10 m)", "computed"),
    _m("landslides.communes[].*", "environment", "Uwaga pod tabelą 5.6 — gmina opracowania SOPO, rok zakończenia i aktualność terenowa", "source_fact"),
    _m("landslides.source.*", "sources", f"Tabela 5.5 — przypis źródła; {_SOURCES_TABLE}", "source_fact"),
    _m("landslides.interpretation_note", "environment", "Uwaga pod nagłówkiem „Osuwiska i ruchy masowe” i w sekcji 10", "metadata"),
    _m("landslides.*", "environment", "Tabele 5.5–5.6 — status, promień, pokrycie opracowaniem SOPO i ostrzeżenia", "computed"),
    # --- 5. Geologia i wody podziemne z PIG-PIB (#320) ---------------------------------------------------------
    _m("geology.schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _m("geology.conditions.items[].geometry_geojson", "environment",
       "layers/geology_conditions.geojson w ZIP (tylko przy dozwolonej redystrybucji)", "source_fact"),
    _m("geology.conditions.items[].overlap_*", "environment", "Tabela 5.7 — pole i udział przecięcia wydzielenia z działką", "computed"),
    _m("geology.conditions.items[].*", "environment",
       "Tabela 5.7 — seria, opis obszaru, warunki budowlane i opracowanie (skala, arkusz, rok) wg źródła", "source_fact"),
    _m("geology.conditions.covered_pct", "environment", "Tytuł tabeli 5.7 — udział działki objęty wydzieleniami mapy", "computed"),
    _m("geology.conditions.*", "environment", "Tabela 5.7 — status części warunków budowlanych, skala mapy i przyczyna", "computed"),
    _m("geology.objects.items[].geometry_geojson", "environment",
       "Mapa 5 (punkty CBDH i CBDG) i layers/geology_objects.geojson w ZIP (tylko przy dozwolonej redystrybucji)", "source_fact"),
    _m("geology.objects.items[].distance_m", "environment",
       "Tabela 5.9 — odległość od obrysu działki do punktu [m] (EPSG:2180)", "computed"),
    _m("geology.objects.items[].*", "environment",
       "Tabela 5.9 — rodzaj, nazwa, głębokość obiektu, przeznaczenie, stratygrafia, rok i likwidacja wg źródła", "source_fact"),
    _m("geology.objects.summary.*", "environment", "Tabela 5.8 — liczby obiektów, najbliższe odległości i największa głębokość", "computed"),
    _m("geology.objects.*", "environment", "Tabele 5.8–5.9 — status części obiektów, przyczyna i obcięcie listy", "computed"),
    _m("geology.not_covered[]", "environment", "Uwaga pod tabelami 5.7–5.9 i sekcja 10 — zagadnienia poza zakresem sekcji", "metadata"),
    _m("geology.source.*", "sources", f"Tabela 5.8 — przypis źródła; {_SOURCES_TABLE}", "source_fact"),
    _m("geology.interpretation_note", "environment", "Uwaga pod nagłówkiem „Geologia i wody podziemne” i w sekcji 10", "metadata"),
    _m("geology.*", "environment", "Tabele 5.7–5.9 — status sekcji, promień, kod przyczyny i ostrzeżenia", "computed"),
    # --- 5. Strefy ochronne i ograniczenia specjalne (#322) -------------------------------------------------------
    _m("special_zones.schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _m("special_zones.cpk.items[].geometry_geojson", "environment",
       "Mapa 5 (obszary CPK) i layers/special_zones_cpk.geojson w ZIP (dane pochodne: przycięte do promienia)", "source_fact"),
    _m("special_zones.cpk.items[].relation", "environment", "Tabela 5.11 — położenie jako pasmo tolerancji ±10 m (within_or_near/outside)", "computed"),
    _m("special_zones.cpk.items[].distance_m", "environment", "Tabela 5.11 — odległość poza pasem, zaokrąglona do 10 m (nigdy 0)", "computed"),
    _m("special_zones.cpk.items[].*", "environment", "Tabela 5.11 — rodzaj, opis ze źródła, podstawa prawna i załączniki (warstwy WFS GUGiK)", "source_fact"),
    _m("special_zones.cpk.summary.*", "environment", "Tabela 5.10 i wiersz ustalenia — liczby obszarów wg rodzaju oraz prawo pierwokupu w pasie ±10 m", "computed"),
    _m("special_zones.cpk.source.*", "sources", f"Tabela 5.10 — przypis źródła; {_SOURCES_TABLE}", "source_fact"),
    _m("special_zones.cpk.*", "environment", "Tabele 5.10–5.11 — status podwarstwy CPK, promień, warstwy bez odpowiedzi i ostrzeżenia", "computed"),
    _m("special_zones.cemeteries.items[].geometry_geojson", "environment",
       "Mapa 5 (cmentarze) i layers/special_zones_cemeteries.geojson w ZIP (dane pochodne: przycięte do promienia)", "source_fact"),
    _m("special_zones.cemeteries.items[].*", "environment",
       "Tabela 5.12 — rodzaj cmentarza (BDOT10k), położenie, odległość zaokrąglona do 10 m i stany względem progów 50 m i 300 m", "computed"),
    _m("special_zones.cemeteries.summary.*", "environment", "Tabela 5.10 i wiersz ustalenia — liczba cmentarzy i najgorszy stan progu", "computed"),
    _m("special_zones.cemeteries.source.*", "sources", f"Tabela 5.10 — przypis źródła; {_SOURCES_TABLE}", "source_fact"),
    _m("special_zones.cemeteries.*", "environment", "Tabele 5.10 i 5.12 — status podwarstwy cmentarzy, promień, pokrycie wydaniem BDOT10k i ostrzeżenia", "computed"),
    _m("special_zones.spa.items[].*", "environment", "Tabela 5.13 — wpis rejestru uzdrowisk (gmina, podstawa prawna, powierzchnie stref A, B, C w ha)", "source_fact"),
    _m("special_zones.spa.source.*", "sources", f"Tabela 5.10 — przypis źródła; {_SOURCES_TABLE}", "source_fact"),
    _m("special_zones.spa.*", "environment", "Tabele 5.10 i 5.13 — status podwarstwy uzdrowisk, gmina, wersja rejestru i ostrzeżenia", "computed"),
    _m("special_zones.closed_areas.*", "environment", "Tabela 5.10 — tereny zamknięte: stała podwarstwa no_coverage (brak publicznego źródła)", "metadata"),
    _m("special_zones.not_covered[]", "environment", "Uwaga pod tabelami 5.10–5.13 i sekcja 10 — zagadnienia poza zakresem sekcji", "metadata"),
    _m("special_zones.interpretation_note", "environment", "Uwaga pod nagłówkiem „Strefy ochronne i ograniczenia specjalne” i w sekcji 10", "metadata"),
    _m("special_zones.*", "environment", "Tabele 5.10–5.13 — status zbiorczy, tolerancja położenia, zaokrąglenie odległości i ostrzeżenia", "computed"),
    # --- 7. Zabytki i ochrona archeologiczna z rejestrów NID (#314) ---------------------------------------------
    _m("heritage.schema_version", "sources", "Tabela 9.3 — wersje kontraktów", "metadata"),
    _m("heritage.objects[].geometry_geojson", "infrastructure",
       "Mapa 5 (geometria Pomników Historii i UNESCO w promieniu wyszukiwania) i layers/heritage.geojson w ZIP", "source_fact"),
    _m("heritage.objects[].distance_m", "infrastructure",
       "Tabela 7.9 — odległość od poligonu działki do obiektu [m] (EPSG:2180); „nie określono” dla obiektów z WMS bez geometrii",
       "computed"),
    _m("heritage.objects[].relation", "infrastructure", "Tabela 7.9 — położenie obiektu względem działki", "computed"),
    _m("heritage.objects[].overlap_share", "infrastructure", "Tabela 7.9 — udział działki objęty obiektem powierzchniowym", "computed"),
    _m("heritage.objects[].method", "infrastructure", "Tabela 7.9 — sposób sprawdzenia (geometria WFS albo próbkowanie WMS)", "metadata"),
    _m("heritage.objects[].*", "infrastructure",
       "Tabela 7.9 — rejestr, nazwa, identyfikator, rodzaj ochrony, rodzaj obiektu i podstawa wpisu ze źródła", "source_fact"),
    _m("heritage.summary.*", "infrastructure",
       "Tabela 7.8 — liczba obiektów wg rejestru, obiekty w kontakcie z działką, najbliższa odległość", "computed"),
    _m("heritage.registers[].*", "infrastructure",
       "Tabela 7.10 — stan sprawdzenia każdego rejestru NID (sprawdzono / usługa niedostępna) i liczba sprawdzonych punktów",
       "computed"),
    _m("heritage.source.*", "sources", f"Tabela 7.8 — przypis źródła (WFS); {_SOURCES_TABLE}", "source_fact"),
    _m("heritage.probe_source.*", "sources", f"Tabela 7.10 — przypis źródła (WMS); {_SOURCES_TABLE}", "source_fact"),
    _m("heritage.interpretation_note", "infrastructure",
       "Uwaga pod nagłówkiem „Zabytki i ochrona archeologiczna” i w sekcji 10", "metadata"),
    _m("heritage.probe_note", "infrastructure", "Uwaga pod tabelą 7.10 — zastrzeżenie do rejestrów sprawdzanych punktowo", "metadata"),
    _m("heritage.*", "infrastructure",
       "Tabele 7.8–7.10 — status, promień wyszukiwania i kod przyczyny", "computed"),
    # --- 7. Infrastruktura i transport --------------------------------------
    _m("utilities_preview.source.*", "sources", f"Tabela 7.1 — źródło; {_SOURCES_TABLE}", "source_fact"),
    _m("utilities_preview.*", "infrastructure",
       "Tabela 7.1 — pokrycie powiatu danymi GESUT w KIUT (bez geometrii sieci)", "source_fact"),
    _m("infrastructure[].network_geometry_geojson", "infrastructure",
       "Mapa 1 — przebieg sieci (warstwa przybliżenia, bez wniosków obliczeniowych)", "approximation"),
    _m("infrastructure[].protection_zone_geojson", "infrastructure",
       "Mapa 1 — techniczna strefa bufora (przybliżenie)", "approximation"),
    _m("infrastructure[].source.*", "sources", _SOURCES_TABLE, "source_fact"),
    _m("infrastructure[].*", "infrastructure",
       "Tabela 7.2 — bufor [m], pole [m²], podstawa i pewność reguły, wpływ na obszar zabudowy",
       "approximation"),
    # --- 8. Jakość, 9. Źródła, bezpieczeństwo -------------------------------
    # --- 8. Macierz jakości (BK-504) ------------------------------------------
    _m("section_quality.legend", "quality",
       "Tabela 8.2 — legenda statusów, świeżości i kodów powodów", "metadata"),
    _m("section_quality.sections[].*", "quality",
       "Tabela 8.1 — macierz sekcji: status, źródło, pobranie, Stan na (data lub jawny powód braku), wydanie, weryfikacja, "
       "świeżość, powody; tabela 8.3 — wiek na dzień eksportu", "metadata"),
    _m("section_quality.*", "quality",
       "Tabele 8.1 i 9.3 — wersja polityki, punkt odniesienia, pochodzenie i suma "
       "kontrolna macierzy", "metadata"),
    # --- Kompletność analizy i status nagłówkowy (AU-104) -------------------------------------
    _m("completeness.sections[].*", "parcel",
       "Strona 1 — tabela kompletności: sekcja, stan (sprawdzono/brak/poza zakresem), podstawa ustalenia MPZP, "
       "status źródła i znacznik weryfikacji", "metadata"),
    _m("completeness.notes[]", "parcel",
       "Strona 1 — zastrzeżenia pod tabelą kompletności (MPZP bez lokalnego wektora, status prawny POG)", "metadata"),
    _m("completeness.headline", "parcel", "Strona 1 — komunikat nagłówkowy kompletności", "metadata"),
    _m("completeness.*", "parcel",
       "Strona 1 — liczba sprawdzonych sekcji, zakres, wersja reguły i pochodzenie kompletności; "
       "tabela 9.3 — wersja reguły", "metadata"),
    _m("headline", "parcel", "Strona 1 — komunikat nagłówkowy kompletności (wiersz „Kompletność analizy”)", "metadata"),
    _m("warnings[].*", "quality", "Tabela 8.4 — ostrzeżenia analizy (kody, poziom, sekcje, treść; ostrzeżenia o tej samej treści zgrupowane)",
       "metadata"),
    _m("sources[].*", "sources", _SOURCES_TABLE, "source_fact"),
    _omit("access_token", "sources",
          "sekret dostępu do API — nigdy nie jest umieszczany w dokumencie PDF"),
)


def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile("^" + re.escape(pattern).replace(r"\*", ".*") + "$")


@lru_cache(maxsize=1)
def _compiled() -> tuple[tuple[re.Pattern[str], FieldMapping], ...]:
    return tuple((_compile(item.pattern), item) for item in FIELD_MAPPINGS)


def mapping_for(path: str) -> FieldMapping | None:
    """Pierwszy wzorzec pasujący do ścieżki liścia (``a.b[].c``)."""
    for regex, item in _compiled():
        if regex.match(path):
            return item
    return None


def unmapped(paths: Iterable[str]) -> list[str]:
    return sorted(path for path in paths if mapping_for(path) is None)


def unused_patterns(paths: Iterable[str]) -> list[str]:
    used = {mapping.pattern for path in paths if (mapping := mapping_for(path)) is not None}
    return [item.pattern for item in FIELD_MAPPINGS if item.pattern not in used]
