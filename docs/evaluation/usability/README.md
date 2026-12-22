# Badanie użyteczności (#355, Task 27.4, BK-607) — jak je przeprowadzić

**Stan: materiały gotowe, badania nie przeprowadzono.** Nie ma jeszcze żadnych wyników; wyników nie wolno uzupełniać danymi zmyślonymi ani „przykładowymi”.

| Plik | Dla kogo | Do czego |
|---|---|---|
| [protocol.md](protocol.md) | moderator | przebieg sesji, pomiar, zasady liczenia |
| [tasks.md](tasks.md) | **tylko moderator** | zadania z kluczem odpowiedzi i kodami błędów |
| [participant-cards.md](participant-cards.md) | uczestnik | te same zadania bez odpowiedzi (wydruk) |
| [consent.md](consent.md) | uczestnik | informacja i zgoda (wydruk, 2 egzemplarze) |
| [questionnaire.md](questionnaire.md) | uczestnik | pytania wstępne, SUS, porównanie raportów (wydruk) |
| [templates/](templates/) | moderator | puste arkusze CSV na wyniki |

## Co robi właściciel

1. **Uzupełnij** pola w nawiasach kwadratowych w `consent.md`. Jeśli badanie wchodzi do pracy dyplomowej, zapytaj promotora, czy uczelnia ma własny wzór zgody lub wymaga opinii komisji.
2. **Umów 5–8 osób** (dopuszczalne do 10), najlepiej z różnym doświadczeniem: ktoś, kto kupował działkę, ktoś z branży, ktoś bez doświadczenia. Bez osób pracujących nad projektem. Sesja trwa ok. 45 minut.
3. **Przygotuj aplikację** (niżej) i zrób **jedną sesję próbną**. Próba nie wchodzi do wyników.
4. **Prowadź sesje** według `protocol.md`, na jednej wersji aplikacji. W trakcie badania nic w niej nie zmieniaj.
5. **Przepisz arkusze** do CSV i policz wyniki (niżej).

## Przygotowanie aplikacji

```bash
docker compose build --build-arg NEXT_PUBLIC_BASEMAP_DEV_NOTE=false frontend
```

```bash
docker compose up -d
```

Pierwsze polecenie ukrywa żółtą notatkę deweloperską, która zasłania część wyniku. Jeśli baza nie ma planów ogólnych Bielska-Białej i Góry Kalwarii, zaimportuj je (ok. 3 min):

```bash
docker compose exec backend python -m app.modules.imports pog-national --terc 246101 --terc 141801
```

Nie importuj planu Pisza (`281603`): działka C sprawdza zachowanie przy braku danych.

**W dniu sesji, przed pierwszym uczestnikiem:** przeanalizuj działki A, B i C, porównaj ekran z kluczem w `tasks.md` i popraw klucz, jeśli źródła się zmieniły. Dane pochodzą z żywych usług publicznych. Jeśli usługa ISOK nie odpowiada (sekcja powodzi „Dane niedostępne”), przełóż sesję albo oznacz T4 i K1 jako `not_run`.

## Po sesjach

Skopiuj szablony do `docs/evaluation/results/usability/` jako `participants.csv` i `tasks.csv`, wypełnij i uruchom:

```bash
python3 backend/scripts/usability_results.py docs/evaluation/results/usability
```

Dozwolone wartości w arkuszach:

| Kolumna | Wartości |
|---|---|
| `participant_id` | `P01`, `P02`… |
| `experience` | `none` (żadne), `private` (prywatnie), `professional` (zawodowo) |
| `order` | `AB`, `BA` |
| `preferred_report` | `app`, `ongeo`, `none` (bez różnicy) albo puste |
| `task_id` + `material` | `T1`–`T8` + `app`; `K1`–`K3` + `app` i `ongeo` |
| `outcome` | `success`, `success_with_help`, `fail`, `abandoned`, `not_run` (wymaga powodu w `note`) |
| `error_codes` | kody z `tasks.md`, kilka rozdziel średnikiem |
| `time_s` | sekundy, z kropką dziesiętną |

Skrypt sprawdza kompletność danych i zapisuje `summary.json` oraz `summary.md`. Potem:

1. dopisz wnioski i konkretne ekrany w `docs/evaluation/usability/report.md`,
2. dodaj wiersz grupy `usability` w `docs/evidence/INDEX.md` i uruchom `python3 backend/scripts/evidence_pack.py generate`,
3. zapisz zmiany UX jako nowe zadania.

Jeśli zbierze się mniej niż 5 osób, raport ma to napisać wprost: „badanie niezrealizowane w zakładanej próbie”.
