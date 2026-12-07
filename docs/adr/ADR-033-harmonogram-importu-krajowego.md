# ADR-033: Harmonogram importu krajowego na kolejce PostgreSQL

- Status: Zaakceptowany
- Data: 2026-11-04
- Dotyczy: BK-806
- Powiązane: ADR-001, ADR-024, ADR-026

## Kontekst

`pog-sync` (ADR-026) ma jedną globalną blokadę doradczą i kolejkę zleceń gmin. Brakowało: partycjonowania `źródło+TERYT` z niezależnymi
dzierżawami, trwałych checkpointów, backoffu, budżetów pobierania, atomowych wydań z wycofaniem, widocznego pokrycia i alertów.

## Decyzja

Scheduler to osobny proces tego samego monolitu (`python -m app.modules.imports scheduler …`, usługa `import-scheduler`) z trwałą
kolejką w PostgreSQL. **Nie wprowadzamy zewnętrznej kolejki**: skala (≈ 2 500 gmin, cykl dobowy), jedna baza i potrzeba transakcyjnej
spójności z rejestrem wersji nie uzasadniają nowego komponentu operacyjnego; `SKIP LOCKED`, dzierżawy i blokady doradcze wystarczają
(próba: 2 500 partycji, 84 cykle, 60 żądań/min/host). Zmiana tej decyzji wymaga nowego ADR.

- `import_partitions`: dzierżawa (`lease_owner/lease_until`) przejmowana jednym `UPDATE … FOR UPDATE SKIP LOCKED` + `pg_try_advisory_xact_lock`
  na `źródło+TERYT`; checkpoint zapisywany z przedłużeniem dzierżawy; zapis wyniku tylko przez właściciela dzierżawy.
- Wada danych (`qa_*`, `gml_*`, `contract_*`) blokuje partycję; błąd operacyjny ma wykładniczy backoff.
- `import_release_manifests`: manifest atomowy, aktywny tylko przy komplecie sukcesów; częściowy = `partial` z pokryciem; rollout
  pilotaż → region → kraj; wycofanie bez kasowania historii (częściowy unikalny indeks `is_active`).
- `import_alert_state`: alerty tylko przy zmianie stanu/progu, z deduplikacją po odcisku przyczyny i przypomnieniem po 24 h.
- Panel: `/operations` + `GET/POST /api/v1/operations/*` z `X-Admin-Key` (fail closed), poza publicznym API analiz.

## Konsekwencje

Dodatkowe 3 tabele (migracja 044) i proces roboczy. Istniejący `pog-sync` pozostaje (kolejka zleceń na żądanie z analizy); scheduler
dopełnia go o partycje, wydania i operacje. Runner partycji POG korzysta z potoku krajowego (ADR-026), więc idempotencję obiektów
zapewnia istniejący import po SHA aktów.
