# Schematy XSD do walidacji plików do pobrania (AU-210)

`tests/test_exports.py` waliduje wygenerowane pliki GPX 1.1 i KML 2.2 względem oficjalnych schematów XSD (biblioteka
`lxml`, zależność tylko deweloperska). Pliki są danymi testowymi — nie są wykonywane ani ładowane przez aplikację.

| Plik | Źródło (pobrano 2026-10-28) | Bajty | SHA-256 pobranego pliku |
| --- | --- | --- | --- |
| `gpx.xsd` | https://www.topografix.com/GPX/1/1/gpx.xsd (GPX 1.1, TopoGrafix) | 26665 | `9e4d1988b862edbe556305b130f8f6f1b29864fefd0dc02d5dab04ccdd1f34d6` |
| `ogckml22.xsd` | https://schemas.opengis.net/kml/2.2.0/ogckml22.xsd (OGC KML 2.2, OGC 07-147r2) | 66132 | `67bb8fd82e7098245360f2aeb2afb561a8eb868ec3660dc06542475f67a4b665` |
| `atom-author-link.xsd` | https://schemas.opengis.net/kml/2.2.0/atom-author-link.xsd | 1973 | `62bb577edde174cfcc68c7edfdab04f49c455d194d83e2dfa9649605126fa884` |
| `xAL.xsd` | http://docs.oasis-open.org/election/external/xAL.xsd (OASIS xAL 2.0, import KML) | 74544 | `cc8353e803f2ccb594cea247b00935477d672f2c5b5affc95a04cb3721a50f0e` |

Jedyna zmiana: w `ogckml22.xsd` adres importu `xAL.xsd` (`http://docs.oasis-open.org/election/external/xAL.xsd`) zastąpiono
ścieżką względną `xAL.xsd`, aby walidacja nie wymagała sieci. Plik po zmianie ma 66087 bajtów (SHA-256 `730efef0c381c8b843a71bd226a5753240a1ea61b8ae703bd27ef7b8c98bfa1c`). Treść schematów poza tym
wierszem jest bez zmian.
