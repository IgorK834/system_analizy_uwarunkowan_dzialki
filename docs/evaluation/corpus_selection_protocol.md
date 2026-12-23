# Protokół doboru rozszerzenia korpusu referencyjnego (wersja 2.0, AU-608, #359)

Spisany 2026-12-22 **przed** pobraniem jakichkolwiek wyników domenowych dla nowych działek. Przed spisaniem odczytano
wyłącznie publiczny wykaz aktów POG Rejestru Urbanistycznego (gmina, status, data obowiązywania; 1331 aktów w
1307 gminach), bo status planu w gminie jest kryterium doboru, a nie wynikiem analizy działki.

## Gminy (lista zamknięta)

| Gmina (TERYT) | Województwo | POG w RU | Po co w próbie |
|---|---|---|---|
| Góra Kalwaria (1418013) | mazowieckie | projekt | dwie działki z audytu, projekt POG, dolina Wisły |
| Poznań (3064011) | wielkopolskie | wiążący | duże miasto, Warta |
| Białystok (2061011) | podlaskie | wiążący | duże miasto, inny dostawca HTML KIMPZP |
| Szczecin (3262011) | zachodniopomorskie | wiążący | duże miasto, Odra |
| Izbicko (1611012) | opolskie | wiążący | gmina wiejska |
| Hel (2211011) | pomorskie | wiążący | wybrzeże, ochrona przyrody |
| Izabelin (1432022) | mazowieckie | wiążący | gmina wiejska przy parku narodowym |
| Wrocław (0264011) | dolnośląskie | projekt | projekt POG, Odra |
| Białowieża (2005022) | podlaskie | brak w wykazie | gmina bez POG, park narodowy |
| Kazimierz Dolny (0614043) | lubelskie | brak w wykazie | gmina bez POG, Wisła, park krajobrazowy |
| Lutowiska (1801052) | podkarpackie | brak w wykazie | gmina bez POG, góry, duże działki |

## Działki

1. Punkty losowane są w granicy gminy (PRG z `backend/app/data/commune_boundaries.geojson`, EPSG:2180) generatorem
   `random.Random("20261222:<TERYT>:<slot>")`, przez odrzucanie punktów spoza granicy. Dla każdego punktu pytany jest
   ULDK `GetParcelByXY`.
2. Trzy sloty na gminę (dla Góry Kalwarii: dwie działki z audytu `141801_4.0701.23/7` i `141801_4.0701.23/8` oraz
   sloty A i C):
   - **A (rdzeń):** pierwsza zwrócona, niezduplikowana działka tej gminy (do 20 punktów). Bez żadnych filtrów.
   - **B (trudny kształt):** pierwsza działka spełniająca kryterium wyłącznie geometryczne: w gminach o
     parzystym numerze wiersza tabeli powyżej (Poznań, Szczecin, Hel, Wrocław, Kazimierz Dolny) co najmniej 100 wierzchołków obrysu,
     w pozostałych powierzchnia powyżej 20 ha (do 150 punktów).
   - **C (warstwa):** punkt losowany wewnątrz wielokąta urzędowej warstwy — dla gmin rzecznych i nadmorskich
     (Góra Kalwaria, Poznań, Białystok, Szczecin, Wrocław, Kazimierz Dolny) obszar zagrożenia powodziowego ISOK,
     dla pozostałych forma ochrony przyrody GDOŚ (do 40 punktów). Dobór warstwowy opisuje zakres badania; nie
     zależy od zachowania aplikacji.
3. Odrzucone są: brak wyniku ULDK, działka innej gminy, duplikat (także z korpusem 1.0), geometria niepoprawna,
   niespełnienie kryterium slotu. Każde odrzucenie trafia do
   `backend/tests/fixtures/reference_corpus/selection_log.json` z powodem.
4. Jeśli slot nie da się wypełnić w limicie prób, zostaje pusty i jest to odnotowane. Żadnej działki nie usuwa się
   ani nie podmienia po poznaniu jej wyników domenowych.
5. „Działka z audytu” zadania obejmuje cztery identyfikatory (nie pięć): 23/7 i 23/8 są nowe, a
   `126105_9.0001.580/4` (Kraków) i `026201_1.0009.1319/4` (Legnica) są już w korpusie 1.0 i nie są powielane.
