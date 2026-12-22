# 08. Narodowy Instytut Dziedzictwa (NID)

**Adresat:** Narodowy Instytut Dziedzictwa — adres kontaktowy z metadanych usług (`inspire@nid.pl`, GetCapabilities usług
`usluga.zabytek.gov.pl`, odczyt 2026-12-21).
**Status 2026-12-21:** właściciel projektu uznał redystrybucję danych NID (`nid_heritage_wfs`, `nid_heritage_wms`) za dopuszczoną w pracy niekomercyjnej (atrybucja obowiązkowa); odpowiedź NID jest wymagana przed użyciem komercyjnym.
**Temat:** Warunki ponownego wykorzystania danych z usług WFS/WMS Pomników Historii, Światowego Dziedzictwa UNESCO oraz rejestru zabytków

Szanowni Państwo,

[nazwa podmiotu] zestawia dla działki ewidencyjnej przecięcie i odległość od Pomników Historii i obiektów Światowego Dziedzictwa
UNESCO (usługi WFS `INSPIRE_WFS_MHD` i `INSPIRE_WFS_WHD`) oraz obiekty rejestru zabytków nieruchomych i archeologicznych
znalezione pod punktami działki (usługi WMS `INSPIRE_IMD` i `INSPIRE_AMD`, GetFeatureInfo). Metadane usług WFS nie podają licencji
ani warunków dostępu; zbiory rejestrów zabytków na dane.gov.pl mają licencję CC BY 4.0. Prosimy o potwierdzenie:

1. Na jakiej licencji udostępniane są warstwy Pomników Historii i Światowego Dziedzictwa oraz usługi WMS rejestru i jaka jest
   wymagana atrybucja?
2. Czy możemy publikować użytkownikowi w serwisie i w pakiecie audytowym wyniki pochodne (nazwa i identyfikator obiektu, relacja,
   odległość, udział działki) oraz — osobno — geometrię obiektów w promieniu 500 m od jednej działki?
3. Czy dostępny jest kanał z geometrią rejestru zabytków nieruchomych i archeologicznych (WFS albo plik), który pozwoliłby na
   obliczenie przecięcia zamiast próbkowania punktów (dziś usługi te są wyłącznie WMS bez geometrii)?
4. Czy dopuszczalne jest buforowanie pełnych warstw WFS przez [6 godzin] w pamięci serwera i odpytywanie usługi WMS do
   12 razy na analizę?

Z poważaniem,
[imię i nazwisko, funkcja, dane kontaktowe]
