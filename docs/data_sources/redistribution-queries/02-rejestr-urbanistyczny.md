# 02. Rejestr Urbanistyczny (plany miejscowe i plany ogólne)

**Adresat:** operator Rejestru Urbanistycznego (<https://rejestr-urbanistyczny.gov.pl>); adres kontaktowy z zakładki „Kontakt”
serwisu (do potwierdzenia przez nadawcę — serwis jest aplikacją przeglądarkową i nie dał się odczytać maszynowo 2026-12-20).
**Temat:** Warunki ponownego wykorzystania danych usług APP MPZP i APP POG (WFS)

Szanowni Państwo,

[nazwa podmiotu] korzysta z publicznych usług WFS `app-mpzp` i `app-pog` (GetCapabilities z 2026-12-20: Fees „Brak
ograniczeń w publicznym dostępie”, AccessConstraints „Brak warunków dostępu i użytkowania”). Dane pochodzą od gmin; serwis
prezentuje je z atrybucją, odnośnikiem do uchwały i datą odczytu. Prosimy o potwierdzenie:

1. Czy dane stref (geometria, symbol, profil, wskaźniki) są udostępniane na nazwanej licencji, a jeśli tak, jakiej?
2. Czy dopuszczalne jest (a) lokalne przechowywanie kopii planów ogólnych i okresowe odświeżanie [co 24 godziny], (b) przechowywanie
   wersji aktów w bazie, (c) dołączanie do pakietu użytkownika surowych fragmentów (geometria i atrybuty stref dla jednej działki)
   oraz wyników pochodnych?
3. Jakie są limity zapytań i preferowane godziny importu krajowego (dziś: współbieżność 3, odstęp ≥ 1,2 s między zapytaniami o
   publikacje)? Czy publiczne API wykazu publikacji (`/api/public/published/query`) jest przewidziane do użytku zewnętrznego
   (2026-12-19 odpowiadało HTTP 400 dla ciała żądania z naszego skryptu)?
4. Jak wskazywać atrybucję: gmina (organ), Rejestr, czy oba?

Z poważaniem,
[imię i nazwisko, funkcja, dane kontaktowe]
