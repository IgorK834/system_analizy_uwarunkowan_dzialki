# 01. Główny Urząd Geodezji i Kartografii (Geoportal)

**Adresat:** GUGiK; kontakt techniczny usług Geoportalu: `sigservicedesk@geoportal.gov.pl` (adres podany na stronie
„Usługi przeglądania WMS i WMTS”, odczyt 2026-12-20); w sprawach licencyjnych także adres z sekcji „Kontakt” na
<https://www.gov.pl/web/gugik> (do potwierdzenia przez nadawcę).
**Temat:** Prośba o potwierdzenie warunków ponownego wykorzystania danych i buforowania kafli usług Geoportalu

Szanowni Państwo,

[nazwa podmiotu] rozwija serwis, który dla wskazanej działki ewidencyjnej zestawia uwarunkowania przestrzenne, zawsze z
informacją o źródle i dacie danych. Korzystamy z publicznych usług GUGiK: ULDK, UUG/EMUiA, słowników PRG Adresy, usług
przeglądania WMS/WMTS (Krajowa Integracja MPZP, plany ogólne gmin, uzbrojenie terenu, ortofotomapa), usług NMT, pobierania
BDOT10k, RCN oraz geometrii granic PRG.

Na stronach Geoportalu (odczyt 2026-12-20) PRG, NMT, BDOT10k i ortofotomapa są opisane jako dostępne bezpłatnie i do
dowolnego wykorzystania, a Regulamin Geoportalu (w mocy od 2024-07-08, § 3) dopuszcza publikację materiałów z podaniem
źródła. Regulamin nie nazywa licencji i nie opisuje buforowania kafli ani zapytań automatycznych. Prosimy o potwierdzenie:

1. **Licencja.** Czy dane PRG, NMT, BDOT10k i ortofotomapy są udostępniane na nazwanej licencji (np. CC BY 4.0 / CC0), a jeśli tak,
   jakiej i z jaką atrybucją? Czy dotyczy ona także odpowiedzi usług ULDK, UUG/EMUiA i słowników PRG Adresy (usługi spoza serwisu
   geoportal.gov.pl)?
2. **Pakiet audytowy.** Czy możemy dołączać do pakietu pobieranego przez użytkownika (a) wartości pochodne (odległość, pole
   przecięcia, klasa) oraz (b) surowe fragmenty geometrii z NMT/BDOT10k/PRG? Pakiet powstaje na żądanie dla jednej działki.
3. **Kafle WMS/WMTS** (Krajowa Integracja MPZP, plany ogólne, uzbrojenie terenu, ortofotomapa). Czy dozwolone jest:
   a) pośredniczenie przez serwer (proxy) i buforowanie kafli na dysku przez [24 godziny dla WMS, 7 dni dla ortofotomapy];
   b) osadzanie kafli ortofotomapy w raporcie PDF przekazywanym użytkownikowi (zestaw kafli wokół jednej działki, atrybucja
      „GUGiK / Geoportal.gov.pl”)? Prosimy o limity (zapytania na sekundę, współbieżność) i granicę masowego pobierania.
4. **RCN.** Czy dane z Rejestru Cen Nieruchomości mogą być publikowane jako statystyki pochodne (mediana, kwartyle, liczność)
   dla okolicy działki, bez wierszy transakcji? Usługa jest opisana jako „rozwiązanie tymczasowe” — czy po 30.09.2026 zmienią się
   adresy lub warunki?
5. Czy zalecany jest identyfikator klienta (nagłówek User-Agent z adresem kontaktowym) dla ruchu automatycznego?
6. **Port Polska (CPK).** Usługa WFS/WMS `mapy.geoportal.gov.pl/wss/ext/CPK/CentralnyPortKomunikacyjny` (obszary zakazów inwestycyjnych,
   prawa pierwokupu, prawa wykonywania badań, plany rezerwacji terenu) ma w metadanych `Fees = NONE` i `AccessConstraints = NONE`, bez nazwanej
   licencji. Czy możemy pokazywać wynik pochodny (relacja do obrysu działki, odległość zaokrąglona do 10 m, opis obszaru i podstawa prawna ze
   źródła) w analizie, raporcie i pakiecie audytowym dla jednej działki, z atrybucją? Czy dopuszczalne jest dołączanie do pakietu przyciętej
   geometrii obszaru? Jaka jest skala map z załączników do rozporządzenia, z których powstały granice (usługa jej nie podaje)?
7. **Mapa glebowo-rolnicza.** Usługa WMS `mapy.geoportal.gov.pl/wss/service/pub/guest/MapaGlebowoRolnicza/MapServer/WMSServer` (tytuł „MapaGlebowoRolnicza
   w skali 1:5000”, wydawca GUGiK) ma w metadanych `Fees = no conditions apply` i `AccessConstraints = otherRestrictions` bez treści. Czy możemy pokazywać
   wynik pochodny (kody kompleksu i typu gleby, podłoże i rok stanu opracowania z GetFeatureInfo w kilku punktach działki, bez geometrii) w analizie,
   raporcie i pakiecie audytowym dla jednej działki, z atrybucją? Czy dostępny jest słownik kodów (KOMPLEKS, TYPPODTYP) i zakres pokrycia kraju?

Planowany zakres: odczyty na żądanie użytkownika (nie hurtowe), z limitami częstotliwości i zachowaniem atrybucji. Nie
odsprzedajemy danych i nie udostępniamy surowych zbiorów osobom trzecim.

Z poważaniem,
[imię i nazwisko, funkcja, dane kontaktowe]

**Dowody w repozytorium:** `docs/data_sources/catalog.yaml` (`redistribution_evidence` źródeł z README).
