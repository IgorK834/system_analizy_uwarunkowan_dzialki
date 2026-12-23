# Macierz pokrycia korpusu referencyjnego 2.0

Plik generowany: `python backend/scripts/reference_corpus_matrix.py`. Nie edytuj ręcznie.
**Nie otwieraj przed drugą sesją** — zawiera cechy wartości oczekiwanych.

64 działek, 18 gmin, 12 województw; korpus 1.0: 30, rozszerzenie: 34 (adnotacje modelu, czekają na przegląd człowieka). Numery to środkowa część `case_id` (`real-NNN-…`).

## Gminy

Status POG według wykazu RU z 2026-12-22.

| Województwo | Gmina (TERYT) | Status POG w RU | Działki |
|---|---|---|---|
| dolnośląskie | Czarny Bór (022104) | brak w wykazie | 021, 022, 023, 024 |
| dolnośląskie | Legnica (026201) | prawnie wiążący lub realizowany | 013, 014, 015, 016, 030 |
| dolnośląskie | Wrocław (026401) | w opracowaniu | 053, 054, 055 |
| lubelskie | Kazimierz Dolny (061404) | brak w wykazie | 059, 060, 061 |
| mazowieckie | Góra Kalwaria (141801) | w opracowaniu | 031, 032, 033, 034 |
| mazowieckie | Izabelin (143202) | prawnie wiążący lub realizowany | 050, 051, 052 |
| mazowieckie | Warszawa (146510) | brak w wykazie | 001, 002, 003, 004 |
| małopolskie | Kraków (126105) | brak w wykazie | 005, 006, 007, 008 |
| opolskie | Izbicko (161101) | prawnie wiążący lub realizowany | 044, 045, 046 |
| podkarpackie | Lutowiska (180105) | brak w wykazie | 062, 063, 064 |
| podlaskie | Białowieża (200502) | brak w wykazie | 056, 057, 058 |
| podlaskie | Białystok (206101) | prawnie wiążący lub realizowany | 038, 039, 040 |
| pomorskie | Hel (221101) | prawnie wiążący lub realizowany | 047, 048, 049 |
| warmińsko-mazurskie | Pisz (281603) | brak w wykazie | 017, 018, 019, 020, 025 |
| warmińsko-mazurskie | Ruciane-Nida (281604) | brak w wykazie | 026 |
| wielkopolskie | Poznań (306401) | prawnie wiążący lub realizowany | 035, 036, 037 |
| zachodniopomorskie | Szczecin (326201) | prawnie wiążący lub realizowany | 041, 042, 043 |
| śląskie | Bielsko-Biała (246101) | prawnie wiążący lub realizowany | 009, 010, 011, 012, 027, 028, 029 |

## Typ przypadku × działki

| Typ przypadku | 1.0 | rozsz. | Działki |
|---|---:|---:|---|
| działki z audytu (4 identyfikatory) | 2 | 2 | 005, 013, 031, 032 |
| gmina: POG wiążący w RU | 12 | 18 | 009, 010, 011, 012, 013, 014, 015, 016, 027, 028, 029, 030, 035, 036, 037, 038, 039, 040, 041, 042, 043, 044, 045, 046, 047, 048, 049, 050, 051, 052 |
| gmina: POG w RU jako projekt | 0 | 7 | 031, 032, 033, 034, 053, 054, 055 |
| gmina: brak POG w wykazie RU | 18 | 9 | 001, 002, 003, 004, 005, 006, 007, 008, 017, 018, 019, 020, 021, 022, 023, 024, 025, 026, 056, 057, 058, 059, 060, 061, 062, 063, 064 |
| działka: strefy POG aktu wiążącego | 7 | 17 | 009, 010, 011, 012, 027, 028, 029, 035, 036, 037, 038, 039, 040, 042, 043, 044, 045, 046, 047, 048, 049, 050, 051, 052 |
| działka: strefy POG projektu | 0 | 6 | 031, 032, 033, 034, 053, 055 |
| działka: POG nieustalony | 23 | 11 | 001, 002, 003, 004, 005, 006, 007, 008, 013, 014, 015, 016, 017, 018, 019, 020, 021, 022, 023, 024, 025, 026, 030, 041, 054, 056, 057, 058, 059, 060, 061, 062, 063, 064 |
| wiele stref POG | 2 | 13 | 028, 029, 036, 039, 040, 041, 042, 043, 044, 045, 046, 047, 048, 049, 055 |
| OUZ: wewnątrz / częściowo / styk | 5 | 9 | 010, 011, 027, 028, 029, 032, 033, 038, 039, 041, 044, 046, 048, 053 |
| OUZ: poza | 2 | 15 | 009, 012, 031, 034, 035, 036, 037, 040, 042, 043, 045, 047, 049, 050, 051, 052, 055 |
| MPZP: wektor (pomiar udziałów) | 3 | 0 | 005, 006, 007 |
| MPZP: discovery KIMPZP | 15 | 9 | 008, 013, 014, 015, 016, 017, 018, 019, 020, 021, 022, 023, 024, 025, 030, 031, 032, 033, 035, 036, 037, 059, 060, 061 |
| MPZP: wiele aktów | 0 | 2 | 031, 032 |
| MPZP: nieustalony | 12 | 25 | 001, 002, 003, 004, 009, 010, 011, 012, 026, 027, 028, 029, 034, 038, 039, 040, 041, 042, 043, 044, 045, 046, 047, 048, 049, 050, 051, 052, 053, 054, 055, 056, 057, 058, 062, 063, 064 |
| KIMPZP HTML: tabela „Obowiązujące MPZP” | 0 | 3 | 031, 032, 033 |
| KIMPZP HTML: tabela APP FeatureInfo | 0 | 3 | 035, 036, 037 |
| KIMPZP HTML: karta vmpzp (tryb wektorowy) | 0 | 3 | 059, 060, 061 |
| KIMPZP: komunikat „brak wyniku” | 0 | 18 | 034, 041, 042, 043, 048, 049, 050, 051, 052, 053, 054, 055, 056, 057, 058, 062, 063, 064 |
| KIMPZP: „brak serwisu” | 0 | 1 | 047 |
| KIMPZP: błąd serwera gminy w HTTP 200 | 0 | 6 | 038, 039, 040, 044, 045, 046 |
| powódź: przecięcie | 8 | 15 | 007, 010, 013, 014, 015, 016, 020, 025, 034, 037, 040, 041, 042, 043, 047, 048, 049, 051, 052, 054, 055, 060, 061 |
| powódź: brak / styk | 22 | 19 | 001, 002, 003, 004, 005, 006, 008, 009, 011, 012, 017, 018, 019, 021, 022, 023, 024, 026, 027, 028, 029, 030, 031, 032, 033, 035, 036, 038, 039, 044, 045, 046, 050, 053, 056, 057, 058, 059, 062, 063, 064 |
| ochrona przyrody: przecięcie | 2 | 25 | 025, 026, 031, 032, 034, 039, 041, 042, 043, 044, 045, 046, 047, 048, 049, 050, 051, 052, 056, 057, 058, 059, 060, 061, 062, 063, 064 |
| ochrona przyrody: brak | 26 | 9 | 001, 002, 004, 005, 006, 007, 009, 010, 011, 012, 013, 014, 015, 016, 017, 018, 019, 020, 021, 022, 023, 024, 027, 028, 029, 030, 033, 035, 036, 037, 038, 040, 053, 054, 055 |
| obrys ≥ 100 wierzchołków | 2 | 12 | 005, 007, 034, 036, 041, 042, 047, 048, 054, 055, 056, 060, 061, 063 |
| powierzchnia > 20 ha | 2 | 18 | 025, 026, 034, 036, 039, 041, 042, 045, 047, 048, 049, 051, 052, 054, 056, 057, 058, 061, 062, 063 |
| kształt złożony | 7 | 10 | 001, 003, 007, 013, 017, 022, 030, 036, 037, 039, 041, 042, 050, 055, 060, 061, 064 |
| teren: płaski | 16 | 8 | 002, 003, 004, 006, 008, 009, 011, 013, 014, 015, 017, 018, 019, 020, 021, 023, 031, 032, 033, 038, 040, 050, 053, 059 |
| teren: umiarkowany / deniwelacja | 12 | 6 | 001, 005, 007, 010, 012, 016, 022, 024, 027, 028, 029, 030, 035, 037, 043, 046, 055, 060 |
| teren: nieustalony | 2 | 20 | 025, 026, 034, 036, 039, 041, 042, 044, 045, 047, 048, 049, 051, 052, 054, 056, 057, 058, 061, 062, 063, 064 |
| miejskie | 25 | 18 | 001, 002, 003, 004, 005, 006, 007, 008, 009, 010, 011, 012, 013, 014, 015, 016, 017, 018, 019, 020, 025, 027, 028, 029, 030, 031, 032, 035, 036, 037, 038, 039, 040, 041, 042, 043, 047, 048, 049, 053, 054, 055, 059 |
| wiejskie | 5 | 16 | 021, 022, 023, 024, 026, 033, 034, 044, 045, 046, 050, 051, 052, 056, 057, 058, 060, 061, 062, 063, 064 |
