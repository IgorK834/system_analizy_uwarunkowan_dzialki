# Diagramy sekwencji

Stan: 2026-12-20. Legenda i oznaczenia w [`README.md`](README.md): `->>` to wywołanie synchroniczne, `-->>` odpowiedź; etykiety **live**, **import**, **snapshot** wskazują sposób dostępu do danych.
Kody HTTP, nagłówki i nazwy pól pochodzą z routerów (`backend/app/routers/analyze.py`, `backend/app/routers/analyze_jobs.py`, `report.py`, `operations.py`) i schematów (`backend/app/schemas/analyze.py`, `analysis_job.py`);
kontrakt opisują też opisy endpointów w OpenAPI (`/docs` działającego backendu).

## 1. Pełna analiza — sukces (ścieżka asynchroniczna, domyślna)

Decyzje: [ADR-045](../adr/ADR-045-analiza-asynchroniczna.md) (zadanie, worker, tokeny), [ADR-048](../adr/ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md) (kolejność źródeł),
[ADR-049](../adr/ADR-049-kanoniczny-uklad-wspolrzednych-i-transformacje.md) (CRS), [ADR-051](../adr/ADR-051-wydania-danych-i-provenance.md) (przypięte wydania).

```mermaid
sequenceDiagram
    autonumber
    actor U as Użytkownik (przeglądarka)
    participant API as backend (POST /analyze)
    participant DB as PostgreSQL/PostGIS
    participant W as worker (analysis_jobs)
    participant ULDK as ULDK (official, live)
    participant ENV as ISOK, GDOŚ, NMT (official, live)
    participant LOC as PostGIS: BDOT10k, POG, MPZP (import)
    participant KIM as KIMPZP + RU (official, live)

    U->>API: POST /analyze {method: parcel_id | point | address | parcels | polygon}
    API->>DB: cache: aktualny wynik dla działki? (sygnatura: kontrakt + wydania + stan POG)
    alt świeży wpis cache
        API-->>U: 200 AnalyzeResponse (access_token, bez zadania)
    else brak wpisu albo force_refresh
        API->>DB: INSERT analysis_jobs (queued), limit głębokości kolejki
        API-->>U: 202 {job_id, access_token zadania, status_url, events_url} + Retry-After: 1
        W->>DB: pobranie zadania FOR UPDATE SKIP LOCKED + dzierżawa
        W->>ULDK: identyfikacja działki (xy=X,Y,2180)
        ULDK-->>W: geometria EPSG:2180 (WKT)
        Note over W: etap geometry: pole, odsunięcie techniczne (przybliżenie, ADR-055)
        W->>DB: single-flight (advisory lock) per działka
        par kontekst środowiskowy
            W->>ENV: WFS ISOK/GDOŚ, NMT (EPSG:2180)
            ENV-->>W: obiekty albo błąd (sekcja unavailable)
        and dane lokalne
            W->>LOC: BDOT10k (droga, zabudowa, pokrycie), pokrycie KIUT
            LOC-->>W: wyniki z przypiętym wydaniem
        end
        W->>LOC: MPZP: wektor wydzieleń (as_of przypięte)
        W->>KIM: discovery aktów (KIMPZP punkt + RU granice aktów)
        KIM-->>W: lista aktów i dokument albo status kanału
        W->>LOC: POG: stan krajowy przypięty raz, wszystkie strefy
        Note over W: jakość sekcji i kompletność (ADR-011, ADR-022)<br/>postęp per sekcja → analysis_jobs.sections
        W->>DB: save_analysis: snapshot + SourceRecord (także nieudane próby) + zamrożony snapshot map + podkład
        W->>DB: zadanie succeeded, analysis_id
        loop polling (If-None-Match, ETag)
            U->>API: GET /analyze/jobs/{job_id} + X-Analysis-Token (token zadania)
            API->>DB: stan zadania
            API-->>U: 200 status, sections, partial_results albo 304
        end
        API-->>U: 200 status=succeeded, result = AnalyzeResponse odtworzony ze snapshotu (z access_token analizy)
    end
```

Uwagi do kontraktu:

* `?wait=true` albo `ANALYSIS_ASYNC_ENABLED=false` daje odpowiedź synchroniczną 200 z tym samym `AnalyzeResponse` (w tej ścieżce `run_analysis` jest wywoływane w żądaniu HTTP; `backend/app/routers/analyze.py`).
* Strumień `GET /analyze/jobs/{id}/events` (SSE) i `DELETE /analyze/jobs/{id}` (anulowanie kooperacyjne) są dostępne; frontend używa pollingu (ADR-045 pkt 4).
* Etapy i ich kolejność: `backend/app/services/analysis_orchestrator.py` (`_analyze_uncached`); sekcje zadania: `parcel`, `environment`, `local_context`, `mpzp`, `pog`, `finalize` (`backend/app/schemas/analysis_job.py`).
* Testy: `backend/tests/test_analysis_jobs_api.py`, `backend/tests/test_analysis_jobs_worker.py`, `backend/tests/test_analysis_singleflight.py`, `backend/tests/test_cache.py`.

## 2. Błąd źródła (częściowy wynik z provenance)

Reguła: awaria źródła nie jest „brakiem ograniczenia” ([ADR-050](../adr/ADR-050-rozlaczne-statusy-wyniku.md)); pozostałe sekcje są liczone dalej; nieudana próba jest zapisana w rejestrze źródeł.

```mermaid
sequenceDiagram
    autonumber
    participant W as worker / run_analysis
    participant ENV as ISOK (official, live)
    participant DB as PostgreSQL
    actor U as Użytkownik

    W->>ENV: WFS GetFeature (limit czasu)
    ENV--xW: timeout / HTTP 5xx / odpowiedź niezgodna z kontraktem
    Note over W: sekcja ryzyka powodziowego = unavailable (nie no_match, nie available, nie 0)<br/>ostrzeżenie + SourceRecord(error_code) + macierz jakości: partial/unavailable
    W->>DB: save_analysis (wynik niepełny, provenance nieudanej próby)
    W->>DB: zadanie succeeded (analiza istnieje, status nagłówkowy partial)
    U->>DB: GET /analyze/jobs/{id}, potem GET /report/{id}
    Note over U: PDF pokazuje sekcję jako niesprawdzoną z powodem, nie „brak zagrożeń”
    U->>W: POST /analyze?force_refresh=true (po powrocie usługi)
    W->>ENV: ponowne pobranie
    ENV-->>W: obiekty
    Note over W: cache nie „leczy” awarii — odświeżenie tworzy nowy snapshot
```

Wyjątki od ścieżki: awaria ULDK (nie ma geometrii) kończy zadanie `failed` z kontrolowanym `ErrorResponse` i `request_id` (kod z `backend/app/routers/error_handlers.py`), a nie wynikiem częściowym;
dla żądania po identyfikatorze działki cache jest sprawdzany przed ULDK, więc gotowy wynik jest dostępny także przy awarii ULDK (D-02, `_run_analysis`).
Testy: `backend/tests/test_failure_injection_analyze.py` (macierz źródło × awaria na prawdziwej aplikacji i PostGIS), `backend/tests/failure_matrix.py`.

## 3. Ręczne wznowienie (manual resume)

Gdy gmina nie udostępnia wektora MPZP, a dokument uchwały jest znany, analiza zapisuje się jako oczekująca na symbol strefy ([ADR-053](../adr/ADR-053-mpzp-wektor-najpierw-i-dowod-z-dokumentu.md), [ADR-005](../adr/ADR-005-manual-mpzp-zone-and-mpzp-pog-compatibility.md)).

```mermaid
sequenceDiagram
    autonumber
    actor U as Użytkownik
    participant API as backend
    participant DB as PostgreSQL
    participant DOC as dokument uchwały (official, snapshot w analysis_pending_documents)

    Note over API,DB: analiza zakończona statusem waiting_for_user_input<br/>dokument przypięty (SHA-256) przy wstrzymaniu
    U->>API: GET /analyze/{id}/pending-document + token analizy
    API->>DB: odczyt przypiętego artefaktu
    API-->>U: 200 PDF inline (ten sam dokument, z którego resume odczyta parametry)
    U->>API: POST /analyze/resume {analysis_id, zone_symbol, access_token}
    alt brak lub zły token
        API-->>U: 403 (jednolicie, niezależnie od istnienia analizy)
    else poprawny token
        API->>DB: blokada wiersza, stan analizy = oczekuje?
        alt analiza nie czeka na symbol
            API-->>U: 409
        else symbol o złym formacie
            API-->>U: 422
        else artefakt nieczytelny
            API-->>U: 503 (analiza nadal czeka)
        else poprawnie
            API->>DOC: parametry strefy z przypiętego dokumentu (bez ponownego pobierania)
            Note over API: assignment_method = manual_user_input, udział strefy nieustalony,<br/>wynik zawsze partial, ocena zgodności MPZP–POG z wersją reguły
            API->>DB: aktualizacja snapshotu (strefa, parametry z dowodem, scenariusz POG)
            API-->>U: 200 AnalyzeResponse
        end
    end
```

Kontrakt: `backend/app/routers/analyze.py` (`analyze_resume`, `get_pending_document`), logika: `backend/app/services/analysis_resume.py`, token: `backend/app/core/access_control.py` (ADR-017, ADR-019).
Testy: `backend/tests/test_analyze_resume.py`, `backend/tests/test_manual_zone_compatibility_e2e.py`, `backend/tests/test_report_manual_zone_compatibility.py`.

## 4. Zapis, odczyt permalinku i ponowny PDF (z snapshotu)

Raport nie uruchamia analizy ani nie odpytuje źródeł ([ADR-054](../adr/ADR-054-odtwarzalny-raport-pdf.md)); mapy i podkład pochodzą ze snapshotu zapisanego razem z analizą.

```mermaid
sequenceDiagram
    autonumber
    actor U as Użytkownik
    participant API as backend
    participant DB as PostgreSQL
    participant RND as WeasyPrint (offline: tylko data:)

    Note over API,DB: zapis (sekwencja 1): analyses + SourceRecord + report_map_snapshot (EPSG:2180) + report_basemap_png
    U->>API: GET /analyze/{id} + X-Analysis-Token
    API->>DB: build_analyze_response_from_analysis
    API-->>U: 200 AnalyzeResponse + X-Snapshot-SHA256 (permalink, no-store)
    U->>API: POST /analyze/{id}/links {purpose: download | share}
    API-->>U: krótkotrwały token linku (15 min albo 30 dni, nie dłużej niż token wydający)
    U->>API: GET /report/{id} (token)
    API->>DB: snapshot analizy + zamrożone mapy
    API->>RND: HTML z szablonu (autoescape), url_fetcher tylko data:
    RND-->>API: bajty PDF (deterministyczne dla tego samego wejścia i export_at)
    API-->>U: 200 application/pdf (raport główny, 10 sekcji)
    U->>API: GET /report/{id}/annex
    API-->>U: 200 application/pdf (Załącznik techniczny: rejestr źródeł, SHA-256, mapowanie pól)
    alt analiza usunięta przez retencję
        API-->>U: 404 ANALYSIS_EXPIRED (po poprawnym tokenie)
    end
```

Kontrakt: `backend/app/routers/analyze.py` (`get_saved_analysis`, `create_analysis_links`), `backend/app/routers/report.py`; generator: `backend/app/services/report.py`.
Testy: `backend/tests/test_report_e2e.py`, `backend/tests/test_report_v3.py` (identyczne bajty), `backend/tests/test_report_pdf.py`, `backend/tests/test_report_map.py`, `backend/tests/test_analyze_resume.py`.

## 5. Pakiet audytowy

Zawartość zależy od `redistribution` w katalogu źródeł, nie od chwili eksportu ([ADR-011](../adr/ADR-011-section-quality-matrix-and-audit-package.md), [ADR-048](../adr/ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md)).

```mermaid
sequenceDiagram
    autonumber
    actor U as Użytkownik
    participant API as backend (GET /report/{id}/audit.zip)
    participant DB as PostgreSQL (snapshot)
    participant CAT as katalog źródeł (catalog.yaml)
    participant V as weryfikator offline (backend/scripts/verify_audit_package.py)

    U->>API: GET /report/{id}/audit.zip + token
    API->>DB: snapshot analizy (bez ponownego odpytywania źródeł)
    API->>CAT: reguła redystrybucji per źródło (allowed | derived_only | forbidden | unconfirmed)
    Note over API: dołącza warstwy pochodne gdy KAŻDE źródło ma allowed/derived_only,<br/>surowe dane tylko przy allowed; reszta = referencja + SHA-256 + powód
    API-->>U: ZIP: analysis.json, sources.json, parcel.geojson (4326), warstwy pochodne, README.md, manifest.json
    U->>V: weryfikacja SHA-256 plików z manifest.json
    V-->>U: zgodny pakiet albo wykryta modyfikacja
```

Kod: `backend/app/modules/reporting/application/audit_export.py`, adapter `backend/app/services/audit_package.py`; testy: `backend/tests/test_audit_export.py`, `backend/tests/test_audit_e2e.py`
(identyczne bajty dla tego samego snapshotu, weryfikator offline, te same strażniki dostępu co PDF), `backend/tests/test_redistribution_evidence.py`.

## 6. Import i publikacja wydania (dane import → analiza)

Dane „import” z diagramów 1 i 5 powstają osobnym procesem; analiza ich nie pobiera w czasie żądania ([ADR-051](../adr/ADR-051-wydania-danych-i-provenance.md), [ADR-033](../adr/ADR-033-harmonogram-importu-krajowego.md), [ADR-026](../adr/ADR-026-krajowy-stan-pog-rejestr-wersji-aktow.md)).

```mermaid
sequenceDiagram
    autonumber
    participant S as import-scheduler / pog-sync (python -m app.modules.imports)
    participant SRC as źródło urzędowe (RU GML, paczki BDOT10k, pliki GUNB)
    participant FS as wolumen import_artifacts
    participant DB as PostgreSQL/PostGIS
    actor OP as Operator
    participant API as backend (/api/v1/operations)

    S->>DB: zadanie z kolejki (partycja: gmina TERC albo powiat)
    S->>SRC: pobranie (strony, checkpoint, wznawianie)
    SRC-->>S: GML / archiwum
    S->>FS: artefakt + SHA-256 (idempotencja: ten sam hash = bez duplikatu)
    S->>S: reprojekcja do EPSG:2180, naprawa topologii (PostGIS), kontrola jakości
    S->>DB: ImportRun, wersje obiektów w wydaniu (data_release_id)
    alt komplet udanych partycji etapu
        OP->>API: POST /api/v1/operations/imports/publish
        API->>DB: atomowy manifest wydania, aktywny
        Note over DB: sygnatura cache się zmienia, więc nowe analizy liczą się od nowa,<br/>zapisane analizy zachowują przypięte wydania
    else niekompletne albo błędne
        API-->>OP: wydanie nieaktywne (poprzednie nadal obowiązuje)
    end
    OP->>API: POST /api/v1/operations/imports/rollback {to_release_id, reason}
    API->>DB: powrót do poprzedniego kompletnego manifestu (historia zostaje)
```

Kod: `backend/app/modules/imports/` (`application/scheduler.py`, `application/national_import.py`, `infrastructure/job_queue.py`, `infrastructure/repository.py`), `backend/app/routers/operations.py`;
polecenia i operacje: `docs/operations/imports.md`, `docs/operations/pog-import.md`. Testy: `backend/tests/test_operations_api.py`, `backend/tests/test_national_import_e2e.py`, `backend/tests/test_imports_pog.py`, `backend/tests/test_pog_import_resume.py`.
Ograniczenie: dla źródeł pobieranych na żywo (ULDK, WFS środowiskowe, KIMPZP) nie ma wydania — snapshot odpowiedzi i `fetched_at` w rejestrze źródeł analizy zastępują przypięcie wersji.
