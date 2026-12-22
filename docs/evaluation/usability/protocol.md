# Protokół badania użyteczności

Wersja 1.0, 2026-12-22. Zmiana po pierwszej właściwej sesji wymaga nowej wersji i rozpoczęcia próby od nowa.

## Pytania badawcze

1. Czy osoba bez pomocy odczyta z wyniku strefę planu ogólnego, wysokość zabudowy, OUZ i zagrożenie powodziowe?
2. Czy myli **brak danych z brakiem ryzyka** albo **projekt planu z planem obowiązującym**? To najważniejsze pytanie badania.
3. Jak odczyt z naszego raportu PDF wypada wobec raportu OnGeo dla tej samej działki?

**Kryterium z Task 24.1 (#327):** strefa planistyczna (T2) i status powodzi (T4) znalezione w ≤ 10 s u co najmniej 4 z 5 osób.

## Próba i warunki

- 5–8 osób (maksymalnie 10), po jednej na sesję. Tak mała próba wykrywa problemy, ale **nie pozwala uogólniać wyników**.
- Laptop, okno co najmniej 1280×800, ta sama przeglądarka dla wszystkich. Wersję aplikacji (`git rev-parse --short HEAD`) zapisz w arkuszu.
- Kolejność rotowana: osoby nieparzyste (P01, P03…) — kolejność `AB`: T7 przed T8 i najpierw raport aplikacji; parzyste — `BA`: T8 przed T7 i najpierw raport OnGeo.

## Przebieg (ok. 45 min)

| Etap | Czas | Co robić |
|---|---|---|
| 1. Zgoda | 5 min | Wręcz `consent.md`, odpowiedz na pytania, podpisy. Nadaj numer P01, P02… |
| 2. Pytania wstępne | 2 min | Część A `questionnaire.md` |
| 3. Zadania T1–T8 | 20 min | Karty po jednej. Po każdej pytanie o trudność 1–5 |
| 4. Porównanie K1–K3 | 10 min | Dwa wydruki PDF działki B: nasz i OnGeo |
| 5. SUS | 3 min | Część B, bez rozmowy w trakcie |
| 6. Rozmowa | 5 min | Część C |

**Wstęp do przeczytania na głos:**

> „Sprawdzamy aplikację, nie Ciebie. Jeśli coś jest niejasne, to problem aplikacji. Proszę, mów na głos, czego szukasz i co myślisz. Nie będę podpowiadać, a na pytania odpowiem po zakończeniu. Możesz przerwać w każdej chwili bez podania powodu.”

## Zasady moderacji

- **Nie podpowiadaj** i nie tłumacz pojęć (OUZ, POG, „w trakcie sporządzania”, „nieustalony”) przed końcem etapu 5. Odpowiadaj: „A jak myślisz?”.
- Nie potwierdzaj ani nie poprawiaj odpowiedzi, także mimiką. Zapisz odpowiedź dosłownie.
- Limit na zadanie: 3 minuty. Po nim powiedz „dziękuję, przejdźmy dalej” (`fail`).
- Jeśli bez pomocy nie da się iść dalej (np. działka nie została znaleziona w T1), pomóż i zapisz `success_with_help`.
- Awaria aplikacji lub źródła to `not_run` z opisem, a nie błąd uczestnika.

## Pomiar

- **Czas:** od końca czytania zadania do podania odpowiedzi na głos. T2–T4 zaczynają się, gdy wynik działki A jest już na ekranie, a panel przewinięty na górę. Myślenie na głos wydłuża czas: w T2 i T4 poproś o odpowiedź od razu, a o komentarz potem.
- **Wynik:** `success` (poprawnie, bez pomocy), `success_with_help`, `fail` (źle lub limit), `abandoned` (rezygnacja), `not_run`.
- **Błędy:** liczba błędnych odpowiedzi podanych po drodze oraz kody z `tasks.md`. Odpowiedź poprawiona samodzielnie to nadal `success`, ale błąd się liczy.
- **Trudność:** 1 = bardzo łatwe, 5 = bardzo trudne.
- **SUS:** pozycje nieparzyste `x − 1`, parzyste `5 − x`, suma × 2,5; zakres 0–100. To nie jest procent.

Podajemy liczby osób (np. „4 z 6”), medianę i zakres czasu udanych prób. Bez testów istotności i bez procentów sugerujących populację.

## Ograniczenia do wpisania w raporcie

Mała próba dobrana przez znajomości; moderator jest autorem aplikacji (uczestnicy mogą być uprzejmi); trzy działki; dane na żywo mogą się różnić między sesjami; w porównaniu raportów uczestnik zna już naszą aplikację, więc wynik może być korzystniejszy dla niej.
