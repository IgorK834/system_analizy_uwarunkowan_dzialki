# ADR-056 — Świadome wyjątki od granic modułów (`app/services`, `app/routers`, korzenie kompozycji) i plan migracji bez przepisywania aplikacji

Status: **Zaakceptowany** 2026-12-20 (Task 8.4, issue #250). Uzupełnia [ADR-001](ADR-001-modular-monolith.md) opisem stanu faktycznego i zasad dalszej migracji; nie zmienia reguł testu granic.
Powiązane: [ADR-001](ADR-001-modular-monolith.md), [ADR-045](ADR-045-analiza-asynchroniczna.md) (worker jako drugi proces tego samego obrazu), [ADR-041](ADR-041-wspolny-limiter-wielu-workerow-migracje.md), [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md).

## Kontekst

ADR-001 (lipiec 2026) przewidywał stopniową migrację logiki z `app/services` do modułów. Pół roku później większość nowego kodu powstała w modułach (`planning` ~19 tys. linii, `imports` ~17 tys., `analysis` ~9 tys.,
`documents` ~3 tys., `reporting` ~2,6 tys., `location` ~2,5 tys.; razem ~54 tys.), ale 94 pliki Pythona w `backend/app/services/` (~33,7 tys. linii) nadal zawiera m.in. orkiestrator analizy, persystencję, raport PDF, cache i parsery MPZP.
Test granic (`backend/tests/test_architecture.py`) sprawdza wyłącznie `backend/app/modules/`; kod w `services`, `routers`, `schemas`, `models` i `core` jest poza jego zasięgiem. Dokumentacja ma opisywać ten stan wprost.

## Decyzje

1. **Granice egzekwowane testem obowiązują w `backend/app/modules/*/{domain,application,infrastructure,api}`.** Reguły (`backend/app/core/architecture.py`): `domain_forbidden_framework`, `domain_illegal_dependency`,
   `application_illegal_dependency`, `api_bypasses_application`, `cross_module_infrastructure`, `cross_module_private`. Test wymaga istnienia ośmiu modułów z ADR-001 i czterech warstw
   (`backend/tests/test_architecture.py::test_all_required_modules_and_layers_exist`) oraz braku frameworków w `app.shared`.
2. **Świadome wyjątki — poza zasięgiem testu, lecz o ustalonym kierunku zależności:**
   * `backend/app/services/*` — legacy warstwa przypadków użycia i adapterów. Zawiera orkiestrator (`analysis_orchestrator.py`), persystencję (`persistence.py`), cache, raport PDF, parsery MPZP i adaptery usług
     (ULDK, ISOK, GDOŚ, KIMPZP). Może importować moduły (59 plików to robi) i `app.shared`; **nowy kod domenowy tu nie powstaje**.
   * `backend/app/routers/*` — cienkie routery HTTP (analizy, raporty, kafle, operacje); routery modułów (`documents`, `location`) są zarejestrowane obok nich w `backend/app/main.py`.
   * **Korzenie kompozycji** (`backend/app/modules/*/composition.py`, `backend/app/modules/analysis/worker_runtime.py`) i punkty wejścia (`__main__.py`) są jedynym miejscem, które składa adaptery i port;
     nie są klasyfikowane jako warstwy, więc mogą importować `app.services` (np. `worker_runtime.py` wywołuje `run_analysis`).
   * **Adaptery infrastruktury modułów wołające `app.services`** są wyłącznie: `backend/app/modules/analysis/infrastructure/environment_wfs.py` (GDOŚ i ISOK), `backend/app/modules/imports/infrastructure/pog/reader.py` (parser GML),
     `backend/app/modules/documents/infrastructure/parser_adapter.py` i `ocr_tesseract.py` (parser dokumentów), `backend/app/modules/documents/composition.py`, `backend/app/modules/planning/api/mpzp_index_cli.py`
     (leniwe importy narzędzi indeksu). Są to znane długi: usługa jest „adaptowana w górę”, nie przeniesiona.
3. **Moduły szkieletowe.** `provenance`, `identity` i `parcels` mają strukturę warstw, ale niemal pusty kod (18, 18 i 85 linii): provenance żyje w `backend/app/shared/provenance.py` i w `backend/app/services/persistence.py`,
   limity i tokeny w `backend/app/core/` (`access_control.py`, `rate_limit.py`), logika działek w `backend/app/services/` (ULDK, geometria). Moduł `location` (wyszukiwanie adresów) istnieje, ale nie jest na liście
   `_REQUIRED_MODULES` testu; jego granice sprawdza ogólny test drzewa modułów.
4. **Zasady migracji (bez „big bang”).**
   * Nowa logika powstaje w module, z portem w `application` i adapterem w `infrastructure` (ADR-001); tak powstały `analysis/application/*` (konteksty), `planning` (silnik wartości) i `imports` (harmonogram).
   * Plik z `services` przenosi się do modułu przy okazji istotnej zmiany funkcjonalnej tego pliku, z zachowaniem publicznego kontraktu endpointu i zielonych testów na każdym kroku; sam „przeprowadzkowy” PR nie jest celem.
   * Importy z modułu do `services` nie rosną: nowy adapter nie może wołać `app.services`, jeśli funkcja może pozostać w module.
   * Zmiana dozwolonego wyjątku wymaga zmiany reguły i testu (jak w ADR-001), nie komentarza `# noqa`.
5. **Worker to ten sam obraz i ten sam kod.** Usługi `worker`, `pog-sync`, `import-scheduler*`, `retention-purge`, `address-index-sync` i `demo-seed` uruchamiają `python -m app.modules.<moduł>` albo `app.maintenance` z tego samego obrazu
   co API (`docker-compose.yml`); nie ma osobnej bazy kodu workera (ADR-045, ADR-001 „Opcjonalny worker”).
6. **Dokumentacja architektury jest weryfikowana testem odniesień.** Pliki `docs/architecture/*.md` i ADR-048…ADR-056 mogą wskazywać tylko istniejące ADR, dokumenty i pliki kodu; test
   (`backend/tests/test_docs_references.py`) sprawdza istnienie numerów ADR cytowanych w kodzie i dokumentacji, lokalnych linków Markdown w `docs/adr` i `docs/architecture` oraz ścieżek w znakach `` ` `` w dokumentach architektury.

## Alternatywy

* **Natychmiastowe przeniesienie `services` do modułów.** Odrzucone: ~34 tys. linii z gęstymi testami; ryzyko regresji większe niż zysk, a nowy kod i tak powstaje w modułach.
* **Rozszerzenie testu granic na `services`.** Odrzucone na teraz: test padłby na istniejących zależnościach i zablokował pracę; wyjątki są jawne w tym ADR i ograniczone do wymienionych plików.
* **Rezygnacja z modułów.** Odrzucone: granice domain/application/infrastructure działają dla ~54 tys. linii w modułach.

## Konsekwencje i ograniczenia

* Czytelnik kodu musi znać dwie topologie: nowa (`modules/`) i historyczna (`services/`). Diagramy komponentów w `docs/architecture/c4.md` pokazują obie.
* Test granic nie wykryje naruszeń w `services`; cykle `services` ↔ `modules` pilnuje przegląd i ten ADR.
* Brak harmonogramu migracji — to decyzja właściciela produktu; ADR określa tylko kierunek i regułę „przy okazji zmiany”.

## Dowody (kod i testy)

* Kod: `backend/app/core/architecture.py`, `backend/app/modules/analysis/composition.py`, `backend/app/modules/analysis/worker_runtime.py`, `backend/app/main.py`, `docker-compose.yml`.
* Testy: `backend/tests/test_architecture.py` (drzewo modułów, fixtures błędne i poprawne, adaptery ekstrakcji), `backend/tests/test_docs_references.py` (odniesienia w dokumentacji).
