# 05. Państwowy Instytut Geologiczny — PIB

**Adresat:** PIG-PIB, zespół usług sieciowych danych geologicznych; adres z zakładki „Kontakt” na <https://www.pgi.gov.pl>
(strony zasad wykorzystania nie udało się odczytać maszynowo 2026-12-20 z powodu ochrony antybotowej serwera; jej nie obchodzono).
**Status 2026-12-21:** dla SOPO (`sopo_rest`) właściciel projektu uznał redystrybucję za dopuszczoną w pracy niekomercyjnej (atrybucja obowiązkowa); odpowiedź PIG-PIB jest wymagana przed użyciem komercyjnym. Projekt nie łączy już SOPO z precyzją EGiB (brak pola i udziału przecięcia, pasmo ±10 m, odległość co 10 m; ADR-064).
**Temat:** Zasady wykorzystania usług GZWP i Atlasu geoinżynierskiego (WFS) w serwisie analizy działek

Szanowni Państwo,

[nazwa podmiotu] zestawia dla działki ewidencyjnej informację o przecięciu z Głównymi Zbiornikami Wód Podziemnych (GZWP) i
danymi geoinżynierskimi oraz — dla SOPO (osuwiska, usługa `geozagrozenia/sopo_obszary`, operacja `identify`) — z
odległością do stref aktywności osuwisk i terenów zagrożonych. GetCapabilities usługi GZWP odsyła w AccessConstraints do strony „Zasady wykorzystania informacji”
PIG-PIB. Prosimy o:

1. wskazanie licencji (np. CC BY 4.0) i wymaganej atrybucji dla usług `hydrogeologia/gzwp`, `geoinz/geoinz_wfs`, `geoinz/pmgip300k`, `hydrogeologia/cbdh_otwory`, `cbdg_otwory` (ArcGIS REST `query`) i `geozagrozenia/sopo_obszary` (opis usługi SOPO wymaga cytowania autorów
   i wskazuje cele niewskazane, m.in. łączenie z EGiB — prosimy o potwierdzenie, że pokazanie orientacyjnej odległości działki do strefy osuwiska jest dopuszczalne);
2. potwierdzenie, że można prezentować użytkownikowi i dołączać do pakietu audytowego wyniki pochodne (przecięcie, powierzchnia,
   nazwa zbiornika, klasa) oraz — osobno — surowe fragmenty geometrii dla jednej działki;
3. limity zapytań i dopuszczalne buforowanie [24 godziny].

Z poważaniem,
[imię i nazwisko, funkcja, dane kontaktowe]
