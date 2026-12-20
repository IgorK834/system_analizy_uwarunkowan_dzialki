# ADR-053 — MPZP: wektor najpierw, dokument jako dowód parametrów, ręczny symbol tylko jawnie

Status: **Zaakceptowany** 2026-12-20 (Task 8.4, issue #250). Syntetyzuje decyzje ADR-004, ADR-005, ADR-016, ADR-020, ADR-035–038 w jedną hierarchię; nie zmienia kodu ani kontraktu.
Powiązane: [ADR-004](ADR-004-mpzp-vector-zones-and-parameter-evidence.md), [ADR-005](ADR-005-manual-mpzp-zone-and-mpzp-pog-compatibility.md), [ADR-016](ADR-016-kimpzp-discovery-acts-and-source-status.md),
[ADR-020](ADR-020-mpzp-acts-ru-channel-precedence-and-state.md), [ADR-021](ADR-021-mpzp-zone-section-detection.md), [ADR-035](ADR-035-kontrakt-stanu-parametrow-i-ustalen-opisowych-mpzp.md),
[ADR-037](ADR-037-indeks-offline-aktow-mpzp-wersje-i-kolejka-przegladu.md), [ADR-038](ADR-038-tabele-skany-zmiany-planu-i-wykaz-gmin-ru.md), [ADR-012](ADR-012-mpzp-llm-extraction.md), [ADR-014](ADR-014-llm-data-handling.md), [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md).

## Kontekst

Gminy publikują MPZP w trzech jakościach: wektor wydzieleń (rzadko, często tylko po ręcznym imporcie), granica aktu z dokumentem (Rejestr Urbanistyczny, KIMPZP) oraz sam dokument (PDF/skan uchwały).
Parametry (wysokość, intensywność, powierzchnia biologicznie czynna) leżą prawie wyłącznie w tekście uchwały. System musi z tych źródeł zbudować wynik, który wskazuje, **skąd** wiadomo, jaka strefa i jaka wartość,
oraz nie udawać pewności tam, gdzie jest tylko kandydat.

## Decyzje

1. **Strefa przestrzenna: wektor najpierw.** Gdy istnieje wersjonowany wektor wydzieleń (`land_use_areas`, wydanie danych), udział każdej strefy to pole przecięcia z pełnym obrysem działki w EPSG:2180
   (`assess_vector_zones`, `backend/app/services/mpzp_zones.py`; `assignment_method = vector_intersection`). Stabilny identyfikator wydzielenia, styczności jako osobne wpisy i ostrzeżenia o nakładaniu
   i niepełnym pokryciu są opisane w ADR-004. Strefy ≥ 5% powierzchni liczą się jako realny `multi_zone` (`_MULTI_ZONE_AREA_RATIO_THRESHOLD_PERCENT`).
2. **Bez wektora: akt i dokument, z nieustalonym udziałem.** Akty z kanałów KIMPZP i Rejestru Urbanistycznego (ADR-016, ADR-020) i dokument uchwały dają `assignment_method = document_candidate`; udział strefy w działce
   pozostaje `None` — moduł **świadomie nie ma** fallbacku „cała działka = jedna strefa” (`backend/app/services/mpzp_zones.py`). Stan ustalenia (`mpzp_status`) jest rozłączny i jawnie rozróżnia `no_match`, brak pokrycia i błąd kanału (ADR-050).
3. **Symbol ręczny jest ostatnim, jawnym fallbackiem.** Gdy gmina nie udostępnia wektora, analiza zapisuje się jako oczekująca, a `POST /analyze/resume` przyjmuje symbol odczytany przez użytkownika z podglądu rastrowego
   (`assignment_method = manual_user_input`); parametry są czytane tylko z dokumentu przypiętego przy wstrzymaniu, wynik ma zawsze status `partial` (`backend/app/services/analysis_resume.py`, ADR-005,
   `backend/tests/test_analyze_resume.py`). `legacy` oznacza zapis sprzed wersjonowania.
4. **Dowód parametru jest częścią wyniku.** Każda wartość niesie cytat (`evidence_text`/`quote`), numer strony, segment, jednostkę redakcyjną, `document_sha256`, `document_version_id`, wersję parsera, metodę ekstrakcji
   (`pdf_text`, `html`, `ocr`, `llm_verified`), skalibrowaną pewność z pasmem i warunki wartości (`MpzpParameterEvidence`, `MpzpStatedValue` w `backend/app/schemas/analyze.py`; ADR-013, ADR-035).
   Sprzeczne kandydatury nie są rozstrzygane automatycznie (`conflict_group_id`), a wartości o różnych warunkach są `conditional`, nie sprzeczne.
5. **Każdy parametr ma stan, nie tylko wartość.** Para (strefa, parametr) jest `stated`, `not_stated_in_text`, `on_drawing` albo ma inny jawny powód braku (`MpzpParameterStatus`); brak w tekście nie jest `0` (ADR-035, ADR-050).
6. **Dowód obrazowy dla skanów i tabel.** Wartość z OCR ma wycinek obrazu strony z ramką (`backend/app/services/mpzp_scan_crop.py`, `backend/tests/test_mpzp_scan_evidence.py`); tabele parametrów są czytane z układu
   strukturalnego (ADR-038, `backend/app/modules/planning/domain/parameter_tables.py`).
7. **Model językowy tylko po bramkach deterministycznych i domyślnie wyłączony.** Wartość z modelu trafia do wyniku wyłącznie przez weryfikator bramek G1–G8 względem tekstu bloku strefy
   (`backend/app/modules/planning/domain/candidate_verifier.py`): przyjęty kandydat ma status `ai_candidate` (nigdy `verified`) i `extraction_method = llm_verified`, a nie zastępuje wartości deterministycznej
   (osobna linia w raporcie, `backend/tests/test_report_model_reading.py`). Bez `MPZP_LLM_ENABLED=true` adapter nie jest tworzony (`backend/app/core/settings.py`; ADR-012, ADR-014).
8. **Człowiek zamyka sprawę.** Wartości ze statusem `needs_review` trafiają do kolejki przeglądu z cytatem i miejscem w dokumencie; decyzja wymaga uzasadnienia (`backend/app/routers/mpzp_review.py`,
   `backend/tests/test_mpzp_review_api.py`, ADR-037). Indeks offline aktów pozwala czytać wartości bez pobierania dokumentu w czasie analizy (`backend/app/services/mpzp_index.py`).

## Alternatywy

* **Zakładać jedną strefę na działkę.** Odrzucone: wymyślony udział 100% i utrata drugiej strefy.
* **Parametry wyłącznie z modelu językowego.** Odrzucone: brak deterministycznej weryfikacji i odtwarzalności; model jest ścieżką opcjonalną.
* **Pobieranie dokumentu przy każdej analizie.** Odrzucone dla ścieżki głównej: kosztowne i niestabilne; dokument jest przypinany i hashowany, a indeks offline obsługuje odczyt (ADR-037).

## Konsekwencje i ograniczenia

* W większości gmin wynik opiera się na `document_candidate`, więc `status` nagłówkowy to często `partial` mimo sprawdzonych sekcji — definicję `complete` opisuje ADR-022.
* Parser nie rozumie rysunków planu; odwołanie do rysunku daje `on_drawing`, nie wartość.
* KIMPZP odpowiada „brak wyniku” dla całej Warszawy, więc kanał jest oznaczany jako niezweryfikowany (`KIMPZP_NO_RESULT_UNVERIFIED`), a nie jako „brak planu” (`docs/operations/kimpzp-outages.md`).
* Kalibracja pewności i progi wdrożenia parsera hybrydowego mają artefakty w repozytorium (`backend/app/core/mpzp_confidence_calibration.json`, `backend/app/core/mpzp_parser_rollout.json`); ich wartości wymagają decyzji właściciela (ADR-013).

## Dowody (kod i testy)

* Kod: `backend/app/services/mpzp_zones.py`, `backend/app/services/analysis_resume.py`, `backend/app/services/mpzp_acts.py`, `backend/app/services/mpzp_index.py`, `backend/app/schemas/analyze.py`,
  `backend/app/modules/planning/domain/zone_scope.py`, `backend/app/modules/planning/domain/mpzp_status.py`.
* Testy: `backend/tests/test_mpzp_vector_zones.py`, `backend/tests/test_mpzp_zones.py`, `backend/tests/test_mpzp_document_candidate.py`, `backend/tests/test_mpzp_status_contract.py`, `backend/tests/test_analyze_resume.py`,
  `backend/tests/test_mpzp_scan_evidence.py`, `backend/tests/test_mpzp_zone_scope.py`, `backend/tests/test_mpzp_review_api.py`, `backend/tests/test_mpzp_index.py`, `backend/tests/test_failure_injection_mpzp_llm.py`.
