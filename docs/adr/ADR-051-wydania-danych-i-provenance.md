# ADR-051 — Wersjonowanie `DataRelease`, przypięte wydanie w analizie i provenance także dla wyniku niepełnego

Status: **Zaakceptowany** 2026-12-20 (Task 8.4, issue #250). Utrwala model wersjonowania obecny w kodzie; nie zmienia schematu bazy ani kontraktu API.
Powiązane: [ADR-003](ADR-003-pog-act-provenance-chain.md) (łańcuch aktu POG), [ADR-008](ADR-008-pog-release-complete-snapshot.md) i [ADR-026](ADR-026-krajowy-stan-pog-rejestr-wersji-aktow.md) (wydanie/stan POG),
[ADR-011](ADR-011-section-quality-matrix-and-audit-package.md), [ADR-036](ADR-036-ru-kanal-adresu-aktu-lancuch-aktow-i-provenance-dokumentu.md), [ADR-037](ADR-037-indeks-offline-aktow-mpzp-wersje-i-kolejka-przegladu.md), [ADR-033](ADR-033-harmonogram-importu-krajowego.md), [ADR-041](ADR-041-wspolny-limiter-wielu-workerow-migracje.md).

## Kontekst

Dane planistyczne zmieniają się (nowe uchwały, nowe paczki BDOT10k, nowe wersje aktów), a analiza zapisana wczoraj musi dać się odtworzyć dziś — razem z raportem i pakietem audytowym — mimo importów, które
zmieniły stan bazy. Jednocześnie wynik niepełny (awaria źródła) musi zachować ślad, co próbowano pobrać i z jakim skutkiem.

## Decyzje

1. **Łańcuch pochodzenia: źródło → artefakt → wydanie → wersja obiektu.** `DataSource`, `SourceArtifact` (SHA-256 treści, idempotencja importu: unikalność `data_source_id + content_hash`),
   `DataRelease` (etykieta wersji, `is_active`, `scope_key` dla źródeł importowanych partiami, np. `powiat:1261`), `ImportRun`, a następnie wersjonowane rekordy (`ParcelVersion`, `PlanningActVersion`,
   `DocumentVersion`) z półotwartym zakresem `[valid_from, valid_to)` i `data_release_id` (`backend/app/models/versioned.py`). Dla wydania i zakresu istnieje najwyżej jedno wydanie aktywne (częściowy indeks `uq_data_releases_active`).
2. **Publikacja i wycofanie nie kasują historii.** Wydanie `DataRelease` ma najwyżej jedną aktywną wersję na źródło i zakres (rollback przełącza aktywne wydanie, nie usuwa poprzedniego). Dla importu krajowego
   harmonogram (ADR-033) publikuje atomowy manifest wydania, aktywny tylko przy komplecie udanych partycji etapu, a rollback wraca do poprzedniego kompletnego manifestu
   (`POST /api/v1/operations/imports/publish` i `/rollback` w `backend/app/routers/operations.py`, `backend/tests/test_operations_api.py`).
3. **Analiza przypina wydania w chwili startu.** Zapis analizy niesie `data_release_ids` (`backend/app/models/analysis.py`); POG przypina krajowy stan raz przed odczytem cech i zapisuje
   `pinned_act_versions` (wersja aktu, skrót treści, `data_release_id`, `artifact_sha256`; `_analyze_pog_local_release` w `backend/app/services/analysis_orchestrator.py`, ADR-026); MPZP przypina `as_of`
   dla całego zestawu wydzieleń. Późniejszy import innej gminy lub nowej wersji aktu nie zmienia historycznego wyniku (`backend/tests/test_pog_national_analysis_e2e.py`).
4. **Cache odpowiada na pytanie „czy wynik nadal jest aktualny”, nie „czy istnieje”.** Sygnatura cache hashuje wersję kontraktu odpowiedzi, tryb parsera MPZP, aktywne wydania i stan POG gminy działki
   (`current_cache_signature` w `backend/app/services/cache.py`, `backend/tests/test_cache.py`, `backend/tests/test_pog_state_cache.py`). Zmiana pól `AnalyzeResponse` wymaga podniesienia `RESULT_CONTRACT_VERSION`.
5. **Provenance jest typem współdzielonym i niezmiennym.** `Provenance` (`source_id`, `fetched_at`, `data_release_id`, `source_artifact_id`, `content_hash`, `request_url`, `operation`, `complete`, `error_code`,
   `data_as_of`) mieszka w `backend/app/shared/provenance.py`; odnośniki są klikalne tylko po weryfikacji składniowej `https` (`is_verified_https_url`, bez potwierdzania dostępności dokumentu).
6. **Rejestr źródeł analizy zapisuje także nieudane próby.** `collect_source_records` w `backend/app/services/persistence.py` tworzy `SourceRecord` dla każdej sekcji, w tym `unavailable`; raport (Załącznik techniczny)
   i pakiet audytowy czytają zapisany snapshot, nie ponawiają zapytań (`backend/tests/test_source_records.py`, `backend/tests/test_audit_model_provenance.py`).
7. **Data danych ≠ data pobrania.** `fetched_at` to chwila pobrania; data stanu zbioru (`data_as_of`) i jej podstawa są osobnymi polami (`backend/app/services/dataset_dates.py`, ADR-027), a świeżość liczy się z jawnej reguły
   per źródło (ADR-011).

## Alternatywy

* **Zawsze czytać „najnowsze” dane.** Odrzucone: raport sprzed tygodnia nie byłby odtwarzalny, a dwie analizy tej samej działki mogłyby się różnić bez śladu przyczyny.
* **Kopia pełnych danych przy każdej analizie.** Odrzucone: koszt miejsca; przypięcie identyfikatorów wydań i skrótów daje to samo przy zachowaniu historii w wersjach.
* **Nadpisywanie rekordów w miejscu.** Odrzucone: brak wycofania i dowodu.

## Konsekwencje i ograniczenia

* Dane historyczne zajmują miejsce; sprzątanie wykonuje retencja (ADR-042), a analiza usunięta przez retencję zwraca `ANALYSIS_EXPIRED`.
* Dla źródeł pobieranych na żywo (ULDK, WFS środowiskowe, KIMPZP) „wydanie” nie istnieje: przypięciem jest zapisany snapshot odpowiedzi i `fetched_at`, nie wersja zbioru. W legendzie oznaczone jako `live`.
* Wydania źródła `pog_app` są rekordami audytowymi; o aktualności POG decyduje stan krajowy (`pog_scope_version`), nie `is_active` (ADR-026).

## Dowody (kod i testy)

* Kod: `backend/app/models/versioned.py`, `backend/app/models/analysis.py`, `backend/app/shared/provenance.py`, `backend/app/services/cache.py`, `backend/app/services/persistence.py`, `backend/app/routers/operations.py`.
* Testy: `backend/tests/test_versioned_model.py`, `backend/tests/test_alembic_integration.py`, `backend/tests/test_operations_api.py`, `backend/tests/test_cache.py`, `backend/tests/test_pog_state_cache.py`,
  `backend/tests/test_pog_national_analysis_e2e.py`, `backend/tests/test_pog_provenance_chain.py`, `backend/tests/test_source_records.py`, `backend/tests/test_audit_model_provenance.py`.
