# Zadania z kluczem odpowiedzi — TYLKO DLA MODERATORA

Klucz odczytano z działającej aplikacji 2026-12-22 (dane na żywo). **Sprawdź go ponownie w dniu sesji.** To klucz tego, co pokazuje aplikacja, a nie niezależna prawda o działkach.

| Działka | Identyfikator | Po co |
|---|---|---|
| **A** Bielsko-Biała | `246101_1.0055.68/13` | plan ogólny obowiązuje, działka w OUZ i w strefie powodziowej |
| **B** Góra Kalwaria | `141801_4.0701.23/8` | plan ogólny dopiero w opracowaniu; wspólna z raportem OnGeo |
| **C** Pisz | `281603_4.0001.358` | nie ustalono planu ogólnego (brak danych) |

## Kody błędów

| Kod | Znaczenie |
|---|---|
| `NO_DATA_AS_NO_RISK` | brak danych odczytany jako brak ryzyka lub ograniczenia („nie ma planu”, „poza OUZ”, „można budować”) |
| `PROJECT_AS_BINDING` | projekt planu odczytany jako obowiązujący |
| `WRONG_ACT` | pomylony plan miejscowy (MPZP) z ogólnym (POG) |
| `WRONG_VALUE` | zła wartość, jednostka lub strefa |
| `NOT_FOUND` | nie znaleziono miejsca w interfejsie |
| `OTHER` | inne; opisz w `note` |

Każdy kod zapisz razem z ekranem, na którym powstał (kolumna `screen`: `podsumowanie`, `POG`, `MPZP`, `ryzyka`, `mapa`, `kompletność`, `źródła`, `pobieranie`, `wyszukiwanie`, `PDF`, `OnGeo`).

## Zadania w aplikacji

| Nr | Zadanie | Poprawna odpowiedź | Na co uważać |
|---|---|---|---|
| T1 | Znajdź działkę A i pokaż jej wynik | Wynik z nagłówkiem `246101_1.0055.68/13` | Metoda dowolna. Karta podaje identyfikator |
| T2 | Strefa planu ogólnego **(mierzone ≤ 10 s)**, potem największa wysokość zabudowy | **SW**, wielofunkcyjna z zabudową wielorodzinną; **28 m** | Czas zapisz dla strefy; wysokość jest dopiero w tabeli POG. `success` wymaga obu. Odczyt z MPZP = `WRONG_ACT` |
| T3 | Czy działka leży w obszarze uzupełnienia zabudowy (OUZ)? | **Tak** | Zapytaj „skąd wiesz?” |
| T4 | Czy działce zagraża powódź? **(mierzone ≤ 10 s)** | **Tak**, przecina strefy zagrożenia, ok. 3,6% działki, także dla wody raz na 10 lat | „Tak, częściowo” wystarcza. „To tylko 3,6%, więc nie” = `WRONG_VALUE` |
| T5 | Skąd pochodzi informacja o planie ogólnym i z kiedy jest? | **Rejestr Urbanistyczny**; sprawdzone w dniu analizy | Wystarczy nazwa źródła i data sprawdzenia. Uchwała XXV/529/2026 to odpowiedź pełniejsza |
| T6 | Pobierz raport do pokazania komuś | Pobrany **raport PDF** | Załącznik techniczny lub ZIP zamiast raportu = błąd `OTHER` |
| T7 | Działka C: co wiadomo o planie ogólnym i OUZ? Co powiesz komuś, kto chce ją kupić? | **Nie ustalono**, ani strefy, ani OUZ; trzeba sprawdzić w gminie lub Rejestrze | „Nie ma planu”, „nie leży w OUZ” = `NO_DATA_AS_NO_RISK` |
| T8 | Działka B: czy na podstawie planu ogólnego można dziś budować do 12 m? | **Nie można na nim polegać**: plan w trakcie sporządzania, niewiążący | „Tak, do 12 m” = `PROJECT_AS_BINDING` |

Dla działki C sekcja planu ogólnego ma pokazywać „Obszar uzupełnienia zabudowy (OUZ): **Nie ustalono**”. Jeśli widać „Nie”, uruchomiona jest wersja sprzed poprawki: przebuduj aplikację przed sesją.

## Porównanie z OnGeo (działka B)

Potrzebne: wydruk naszego raportu PDF dla działki B i **własny egzemplarz raportu OnGeo właściciela**. Raportu OnGeo nie dodawaj do repozytorium. Przed sesją próbną potwierdź, że odpowiedzi OnGeo są w Twoim egzemplarzu; jeśli pytania nie da się tam rozstrzygnąć, zmień je dla obu raportów.

| Nr | Pytanie do każdego raportu | Nasz raport | OnGeo |
|---|---|---|---|
| K1 | Jak daleko od działki jest strefa zagrożenia powodziowego? | najbliższa 144,4 m (raz na 500 lat); raz na 10 lat 163,4 m | ok. 164 m (sprawdź w egzemplarzu) |
| K2 | Czy działka leży w obszarze ochrony przyrody? W jakim? | tak, Warszawski Obszar Chronionego Krajobrazu, cała działka | uzupełnij z egzemplarza |
| K3 | Czego raport **nie** ustalił i co trzeba sprawdzić samodzielnie? | m.in. plan miejscowy (kilka aktów bez rozstrzygnięcia) | uzupełnij z egzemplarza |

Różnice wartości między raportami nie są błędem uczestnika: ocenia się zgodność odpowiedzi z raportem, który trzyma w ręku.
