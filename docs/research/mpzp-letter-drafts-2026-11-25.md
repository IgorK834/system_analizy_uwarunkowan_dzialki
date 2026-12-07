# Projekty pism — pozyskanie danych MPZP (do wysłania przez właściciela)

Projekty do uzupełnienia danymi nadawcy (pola w nawiasach kwadratowych) i wysłania przez właściciela. Rejestr decyzji:
[mpzp-owner-decisions-2026-11-25.md](mpzp-owner-decisions-2026-11-25.md), pkt 3.3 i 3.4.

---

## 1. Do administratora Miejskiego Systemu Informacji Przestrzennej Krakowa (MP-14)

**Adresat:** administrator serwisu MSIP Kraków (adres wskazany w regulaminie serwisu `msip.um.krakow.pl`)
**Temat:** Prośba o zgodę na wykorzystanie usługi WFS planów miejscowych w serwisie analizy działek

Szanowni Państwo,

[nazwa podmiotu] rozwija serwis, który dla wskazanej działki ewidencyjnej zestawia uwarunkowania planistyczne
(m.in. przeznaczenie terenu i parametry zabudowy z miejscowego planu zagospodarowania przestrzennego), zawsze z odnośnikiem
do tekstu uchwały i z informacją o źródle oraz dacie danych.

Regulamin serwisu MSIP wymaga zgody administratora na ciągłe, zorganizowane dalsze udostępnianie fragmentów serwisu.
Zwracamy się o zgodę na korzystanie z usługi WFS `Obserwatorium/BP_MPZP` (warstwy granic obowiązujących planów oraz
przeznaczeń terenu) w następującym zakresie:

1. odczyt geometrii i atrybutów wydzieleń dla działek wskazanych przez użytkowników (zapytania przestrzenne o ograniczonym
   zasięgu, z limitem częstotliwości);
2. przechowywanie wyników zapytań w pamięci podręcznej przez okres [np. 7 dni] wyłącznie w celu obsługi analizy;
3. prezentacja użytkownikowi symbolu i przeznaczenia strefy wraz z atrybucją „Źródło: MSIP Kraków” i datą odczytu;
4. bez odsprzedaży i bez udostępniania surowego zbioru danych osobom trzecim.

Chętnie przekażemy informacje o zauważonych rozbieżnościach między warstwą a tekstem uchwał. Prosimy o informację o
warunkach zgody (w tym ewentualnych opłatach i wymaganej formie atrybucji).

Z poważaniem,
[imię i nazwisko, funkcja, dane kontaktowe]

---

## 2. Do wydawcy dzienników urzędowych województw / ABCPro (MP-17)

**Adresat:** wydawca dziennika urzędowego województwa [nazwa] (urząd wojewódzki) — do wiadomości: dostawca platformy (ABCPro)
**Temat:** Zapytanie o warunki pobierania aktów w formacie XML (pliki ZIPX) z dziennika urzędowego

Szanowni Państwo,

[nazwa podmiotu] analizuje treść uchwał w sprawie miejscowych planów zagospodarowania przestrzennego publikowanych w
dziennikach urzędowych województw. Serwis dziennika udostępnia publicznie interfejs `/api/eli/…`; w podpisie aktu
wskazany jest plik `shadow_plik.zipx` zawierający tekst aktu w formacie XML, który nie jest jednak linkowany w interfejsie
użytkownika.

Uprzejmie prosimy o informację:

1. czy pobieranie plików ZIPX (tekst aktu w XML) dla aktów w sprawie MPZP jest dozwolone i na jakich warunkach
   (limit częstotliwości, godziny, identyfikacja klienta);
2. czy istnieje udokumentowany, zalecany sposób pobierania tych plików lub wyszukiwania aktu po numerze uchwały;
3. od której daty akty są dostępne w tej postaci.

Planowany zakres to pobieranie pojedynczych aktów na żądanie (nie hurtowe), z zachowaniem informacji o źródle i
z poszanowaniem limitów serwisu. Nie zamierzamy udostępniać plików osobom trzecim.

Z poważaniem,
[imię i nazwisko, funkcja, dane kontaktowe]
