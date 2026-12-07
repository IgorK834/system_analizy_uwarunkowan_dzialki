# Kontrakt nieosobowych danych EGiB z powiatowych usług WFS (AU-212, SW1)

Spike wykonany 2026-10-28 na dwóch powiatach korpusu referencyjnego. Wynik: **`contract_required`** — usługi publikują
kolumny, ale nie wartości. Szczegóły i zamrożone odpowiedzi: `backend/tests/fixtures/source_contracts/egib/`; źródło w
katalogu: `egib_powiat_wfs`.

| Powiat | Usługa | Typ / układ | Rekordy | `POLE_EWIDENCYJNE` | `KLASOUZYTKI_EGIB` | `GRUPA_REJESTROWA` | Warstwa użytków |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1465 Warszawa | `https://wms2.um.warszawa.pl/geoserver/wfs/wfs` (GeoServer, WFS 2.0.0) | `wfs:dzialki`, EPSG:2178 | 287 751 | 0 z wartością | 0 z wartością | w schemacie, 0 z wartością | brak |
| 0262 Legnica | `https://wms.legnica.eu/iip/ows` (MapServer, WFS 2.0.0) | `ms:dzialki`, EPSG:2176 | 25 697 (próbka 3000) | 0 z 3000 | 0 z 3000 | w schemacie | brak |

Pozostałe wnioski:

- Wzorcowa usługa GUGiK (`mapy.geoportal.gov.pl/wss/service/wzorcowy_wfs_egib2zsin`) zwróciła Bad Gateway (2026-10-28).
  KIEG jest wyłącznie WMS (`kieg_wms` w katalogu, ADR-025).
- Opis usługi Legnicy ogranicza dane pobierane bez opłat do zakresu z art. 40a ust. 2 pkt 1 ustawy Prawo geodezyjne i
  kartograficzne — to wyjaśnia puste atrybuty, ale nie jest potwierdzeniem prawa do ponownego wykorzystania wartości.
- Nginx Legnicy odpowiada **403** na parametr `FILTER` zawierający adres `http://` (deklarację przestrzeni nazw FES); filtr
  bez przestrzeni nazw działa w obu usługach. GeoServer Warszawy odpowiada **400** na `startIndex` bez `sortBy`; adapter
  dodaje `sortBy=ID_DZIALKI`.
- Żądanie adaptera: `typeNames`, `srsName`, `count=100`, `startIndex=0`, `sortBy=ID_DZIALKI`,
  `PROPERTYNAME=ID_DZIALKI,NUMER_DZIALKI,NUMER_OBREBU,NAZWA_OBREBU,NAZWA_GMINY,POLE_EWIDENCYJNE,KLASOUZYTKI_EGIB,DATA`
  i `FILTER` po `ID_DZIALKI`. Geometria i atrybuty osobowe nie są żądane.
- Rzeczywista odpowiedź to `unknown` z kodem `EGIB_ATTRIBUTES_EMPTY` (usługa zna działkę, nie publikuje wartości), nie
  „brak użytku”. Warszawa pomija puste elementy, Legnica zwraca je puste — oba przypadki są zamrożone i testowane.

## Powtórna kontrola

```bash
python backend/scripts/probe_egib_contract.py --sample 500   # kod wyjścia 1, dopóki któryś powiat nie publikuje wartości
```

Powiat można potwierdzić (`contract_confirmed`), gdy skrypt pokazuje opublikowane wartości, a jednostka powierzchni i format
klasoużytków zostały sprawdzone na tych danych (ręcznie, na kilku działkach, z niezależnym źródłem). Wtedy w katalogu
`egib_powiat_wfs` dopisz zasób `parcels_<kod powiatu>` (`type_name`, `source_crs`, `field_units: {POLE_EWIDENCYJNE: m2|ha}`),
zamroź rzeczywiste odpowiedzi trzech gmin i zmień status na `production`. Do tego czasu wartości testów parsera są
syntetyczne (wstawione w rzeczywistą strukturę odpowiedzi).
