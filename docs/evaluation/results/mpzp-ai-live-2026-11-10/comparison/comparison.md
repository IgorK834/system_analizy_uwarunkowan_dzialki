# Porównanie silników parsera MPZP (PV3-03)

Plik jest generowany z wyników silników; nie jest edytowany ręcznie. Porównanie jest sparowane: każdy silnik oceniono na tych samych parach (próbka, strefa, parametr) tego samego manifestu.

- silnik odniesienia: `v3`; silniki: `v3`, `hybrid`;
- `annotations_sha256`: `19f1faf273e4a6d1f063c518cf84f9fde6ef4014975860e73db0c9a3046751ff`; `corpus_sha256`: `d32dd895374bdef98e65ba01a9eb890243124f708a686ad9e64db9b460ccd186`;
- przedziały: bootstrap po próbkach (klastrach), 2000 losowań, ziarno 603; test McNemara dokładny, dwustronny; przy mniej niż 5 próbkach w wycinku przedział nie jest podawany.

## Metryki każdego silnika

| Silnik | Precision | Recall | Dokładność wartości (znalezione) | Przypisanie do strefy (wg wartości) | `source_consistent` | Dokładność end-to-end ze źródłem |
|---|---|---|---|---|---|---|
| `v3` | 1.000 (248/248) | 0.992 (248/250) | 0.940 (233/248) | 1.000 (118/118) | 0.975 (355/364) | 0.896 (224/250) |
| `hybrid` | 1.000 (248/248) | 0.992 (248/250) | 0.940 (233/248) | 1.000 (118/118) | 0.976 (373/382) | 0.896 (224/250) |

### Metryki według formatu

| Wycinek | Silnik | Precision | Recall | `source_consistent` | End-to-end ze źródłem |
|---|---|---|---|---|---|
| `html` | `v3` | 1.000 (23/23) | 1.000 (23/23) | 0.925 (37/40) | 0.739 (17/23) |
| `html` | `hybrid` | 1.000 (23/23) | 1.000 (23/23) | 0.925 (37/40) | 0.739 (17/23) |
| `ocr_real` | `v3` | 1.000 (2/2) | 1.000 (2/2) | 1.000 (2/2) | 1.000 (2/2) |
| `ocr_real` | `hybrid` | 1.000 (2/2) | 1.000 (2/2) | 1.000 (3/3) | 1.000 (2/2) |
| `ocr_simulated` | `v3` | 1.000 (21/21) | 0.913 (21/23) | 1.000 (32/32) | 0.391 (9/23) |
| `ocr_simulated` | `hybrid` | 1.000 (21/21) | 0.913 (21/23) | 1.000 (49/49) | 0.391 (9/23) |
| `pdf_table` | `v3` | 1.000 (10/10) | 1.000 (10/10) | 1.000 (10/10) | 1.000 (10/10) |
| `pdf_table` | `hybrid` | 1.000 (10/10) | 1.000 (10/10) | 1.000 (10/10) | 1.000 (10/10) |
| `pdf_text` | `v3` | 1.000 (192/192) | 1.000 (192/192) | 0.979 (274/280) | 0.969 (186/192) |
| `pdf_text` | `hybrid` | 1.000 (192/192) | 1.000 (192/192) | 0.979 (274/280) | 0.969 (186/192) |

### Metryki według gminy

| Wycinek | Silnik | Precision | Recall | `source_consistent` | End-to-end ze źródłem |
|---|---|---|---|---|---|
| `Białystok` | `v3` | 1.000 (14/14) | 1.000 (14/14) | 1.000 (29/29) | 1.000 (14/14) |
| `Białystok` | `hybrid` | 1.000 (14/14) | 1.000 (14/14) | 1.000 (29/29) | 1.000 (14/14) |
| `Bielsko-Biała` | `v3` | 1.000 (15/15) | 1.000 (15/15) | 1.000 (18/18) | 1.000 (15/15) |
| `Bielsko-Biała` | `hybrid` | 1.000 (15/15) | 1.000 (15/15) | 1.000 (18/18) | 1.000 (15/15) |
| `Kraków` | `v3` | 1.000 (44/44) | 1.000 (44/44) | 1.000 (50/50) | 1.000 (44/44) |
| `Kraków` | `hybrid` | 1.000 (44/44) | 1.000 (44/44) | 1.000 (50/50) | 1.000 (44/44) |
| `Krzemieniewo` | `v3` | 1.000 (9/9) | 1.000 (9/9) | 1.000 (34/34) | 1.000 (9/9) |
| `Krzemieniewo` | `hybrid` | 1.000 (9/9) | 1.000 (9/9) | 1.000 (34/34) | 1.000 (9/9) |
| `Legnica` | `v3` | 1.000 (10/10) | 1.000 (10/10) | 1.000 (10/10) | 1.000 (10/10) |
| `Legnica` | `hybrid` | 1.000 (10/10) | 1.000 (10/10) | 1.000 (10/10) | 1.000 (10/10) |
| `Mogilany` | `v3` | 1.000 (8/8) | 0.800 (8/10) | 1.000 (11/11) | 0.800 (8/10) |
| `Mogilany` | `hybrid` | 1.000 (8/8) | 0.800 (8/10) | 1.000 (14/14) | 0.800 (8/10) |
| `Ostrów Wielkopolski` | `v3` | 1.000 (33/33) | 1.000 (33/33) | 1.000 (39/39) | 1.000 (33/33) |
| `Ostrów Wielkopolski` | `hybrid` | 1.000 (33/33) | 1.000 (33/33) | 1.000 (39/39) | 1.000 (33/33) |
| `Pisz` | `v3` | null (no_eligible_cases) | null (no_eligible_cases) | null (no_source_checks) | null (no_eligible_cases) |
| `Pisz` | `hybrid` | null (no_eligible_cases) | null (no_eligible_cases) | null (no_source_checks) | null (no_eligible_cases) |
| `Raszków` | `v3` | 1.000 (11/11) | 1.000 (11/11) | 1.000 (26/26) | 1.000 (11/11) |
| `Raszków` | `hybrid` | 1.000 (11/11) | 1.000 (11/11) | 1.000 (26/26) | 1.000 (11/11) |
| `Stare Miasto` | `v3` | 1.000 (2/2) | 1.000 (2/2) | 1.000 (2/2) | 1.000 (2/2) |
| `Stare Miasto` | `hybrid` | 1.000 (2/2) | 1.000 (2/2) | 1.000 (3/3) | 1.000 (2/2) |
| `Szczytno` | `v3` | 1.000 (32/32) | 1.000 (32/32) | 0.864 (38/44) | 0.812 (26/32) |
| `Szczytno` | `hybrid` | 1.000 (32/32) | 1.000 (32/32) | 0.864 (38/44) | 0.812 (26/32) |
| `Warszawa` | `v3` | 1.000 (47/47) | 1.000 (47/47) | 1.000 (61/61) | 0.745 (35/47) |
| `Warszawa` | `hybrid` | 1.000 (47/47) | 1.000 (47/47) | 1.000 (75/75) | 0.745 (35/47) |
| `Łódź` | `v3` | 1.000 (23/23) | 1.000 (23/23) | 0.925 (37/40) | 0.739 (17/23) |
| `Łódź` | `hybrid` | 1.000 (23/23) | 1.000 (23/23) | 0.925 (37/40) | 0.739 (17/23) |

## Porównanie sparowane: `v3` → `hybrid`

Par łącznie: 423. Różnica = odsetek `hybrid` − odsetek `v3`; „tylko odniesienie / tylko kandydat” to pary niezgodne (b, c).

### wartość dokładna (tp_exact) wśród par z wartością w adnotacji

| Wycinek | pary | próbki | odniesienie | kandydat | różnica | 95% CI | b / c | p McNemar |
|---|---:|---:|---:|---:|---:|---|---|---:|
| `overall` | 250 | 20 | 233/250 | 233/250 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |
| `format=html` | 23 | 2 | 20/23 | 20/23 | +0.000 | n/a | 0 / 0 | n/a |
| `format=ocr_real` | 2 | 1 | 2/2 | 2/2 | +0.000 | n/a | 0 / 0 | n/a |
| `format=ocr_simulated` | 23 | 2 | 9/23 | 9/23 | +0.000 | n/a | 0 / 0 | n/a |
| `format=pdf_table` | 10 | 1 | 10/10 | 10/10 | +0.000 | n/a | 0 / 0 | n/a |
| `format=pdf_text` | 192 | 14 | 192/192 | 192/192 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |
| `gmina=Białystok` | 14 | 1 | 14/14 | 14/14 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Bielsko-Biała` | 15 | 1 | 15/15 | 15/15 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Kraków` | 44 | 3 | 44/44 | 44/44 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Krzemieniewo` | 9 | 1 | 9/9 | 9/9 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Legnica` | 10 | 1 | 10/10 | 10/10 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Mogilany` | 10 | 2 | 8/10 | 8/10 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Ostrów Wielkopolski` | 33 | 2 | 33/33 | 33/33 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Raszków` | 11 | 1 | 11/11 | 11/11 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Stare Miasto` | 2 | 1 | 2/2 | 2/2 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Szczytno` | 32 | 2 | 32/32 | 32/32 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Warszawa` | 47 | 3 | 35/47 | 35/47 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Łódź` | 23 | 2 | 20/23 | 20/23 | +0.000 | n/a | 0 / 0 | n/a |
| `split=development` | 89 | 7 | 86/89 | 86/89 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |
| `split=final` | 161 | 13 | 147/161 | 147/161 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |

### wartość dokładna i z właściwego źródła (source-aware) wśród tych samych par

| Wycinek | pary | próbki | odniesienie | kandydat | różnica | 95% CI | b / c | p McNemar |
|---|---:|---:|---:|---:|---:|---|---|---:|
| `overall` | 250 | 20 | 224/250 | 224/250 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |
| `format=html` | 23 | 2 | 17/23 | 17/23 | +0.000 | n/a | 0 / 0 | n/a |
| `format=ocr_real` | 2 | 1 | 2/2 | 2/2 | +0.000 | n/a | 0 / 0 | n/a |
| `format=ocr_simulated` | 23 | 2 | 9/23 | 9/23 | +0.000 | n/a | 0 / 0 | n/a |
| `format=pdf_table` | 10 | 1 | 10/10 | 10/10 | +0.000 | n/a | 0 / 0 | n/a |
| `format=pdf_text` | 192 | 14 | 186/192 | 186/192 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |
| `gmina=Białystok` | 14 | 1 | 14/14 | 14/14 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Bielsko-Biała` | 15 | 1 | 15/15 | 15/15 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Kraków` | 44 | 3 | 44/44 | 44/44 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Krzemieniewo` | 9 | 1 | 9/9 | 9/9 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Legnica` | 10 | 1 | 10/10 | 10/10 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Mogilany` | 10 | 2 | 8/10 | 8/10 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Ostrów Wielkopolski` | 33 | 2 | 33/33 | 33/33 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Raszków` | 11 | 1 | 11/11 | 11/11 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Stare Miasto` | 2 | 1 | 2/2 | 2/2 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Szczytno` | 32 | 2 | 26/32 | 26/32 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Warszawa` | 47 | 3 | 35/47 | 35/47 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Łódź` | 23 | 2 | 17/23 | 17/23 | +0.000 | n/a | 0 / 0 | n/a |
| `split=development` | 89 | 7 | 83/89 | 83/89 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |
| `split=final` | 161 | 13 | 141/161 | 141/161 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |

### fałszywy alarm (fp) wśród par bez wartości w adnotacji

| Wycinek | pary | próbki | odniesienie | kandydat | różnica | 95% CI | b / c | p McNemar |
|---|---:|---:|---:|---:|---:|---|---|---:|
| `overall` | 173 | 20 | 0/173 | 0/173 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |
| `format=html` | 13 | 2 | 0/13 | 0/13 | +0.000 | n/a | 0 / 0 | n/a |
| `format=ocr_real` | 16 | 2 | 0/16 | 0/16 | +0.000 | n/a | 0 / 0 | n/a |
| `format=ocr_simulated` | 13 | 2 | 0/13 | 0/13 | +0.000 | n/a | 0 / 0 | n/a |
| `format=pdf_table` | 8 | 1 | 0/8 | 0/8 | +0.000 | n/a | 0 / 0 | n/a |
| `format=pdf_text` | 123 | 13 | 0/123 | 0/123 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |
| `gmina=Białystok` | 4 | 1 | 0/4 | 0/4 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Bielsko-Biała` | 12 | 1 | 0/12 | 0/12 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Kraków` | 46 | 3 | 0/46 | 0/46 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Legnica` | 8 | 1 | 0/8 | 0/8 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Mogilany` | 8 | 2 | 0/8 | 0/8 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Ostrów Wielkopolski` | 12 | 2 | 0/12 | 0/12 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Pisz` | 9 | 1 | 0/9 | 0/9 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Raszków` | 16 | 1 | 0/16 | 0/16 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Stare Miasto` | 7 | 1 | 0/7 | 0/7 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Szczytno` | 4 | 2 | 0/4 | 0/4 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Warszawa` | 34 | 3 | 0/34 | 0/34 | +0.000 | n/a | 0 / 0 | n/a |
| `gmina=Łódź` | 13 | 2 | 0/13 | 0/13 | +0.000 | n/a | 0 / 0 | n/a |
| `split=development` | 82 | 7 | 0/82 | 0/82 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |
| `split=final` | 91 | 13 | 0/91 | 0/91 | +0.000 | [+0.000; +0.000] | 0 / 0 | n/a |

## Bramki odrzuceń kandydatów

- `v3`: silnik nie zgłosił odrzuceń (brak bramek albo żaden kandydat nie został odrzucony).
### `hybrid`

| Bramka | odrzucone | wartość była poprawna | wartość była błędna | bez wartości liczbowej |
|---|---:|---:|---:|---:|
| `G5` | 8 | 0 | 0 | 8 |
| `G6` | 6 | 0 | 0 | 6 |
| `G7` | 9 | 0 | 0 | 9 |

„Wartość była poprawna” oznacza odrzucenie wartości zgodnej z adnotacją (koszt bramki dla recall); „błędna” — słuszne odrzucenie.

## Koszt i opóźnienie (obserwacje, nie wynik merytoryczny)

Wartości zależą od środowiska i biegu; w trybie odtwarzania tokeny, opóźnienie modelu i koszt pochodzą z nagrania odpowiedzi, a nie z bieżącego wywołania. `—` oznacza „silnik nie raportuje”, nie zero.

| Silnik | wywołania | tokeny wejściowe | tokeny wyjściowe | czas ścienny p50 / p95 [ms] | opóźnienie modelu p50 / p95 [ms] | koszt łącznie [USD] | na dokument | na strefę |
|---|---:|---:|---:|---|---|---:|---:|---:|
| `v3` | 0 | — | — | 49.2 / 109.2 | — / — | — | — | — |
| `hybrid` | 69 | 155 383 | 70 541 | 24833.3 / 58726.3 | 24765.1 / 58591.6 | 0.7621 | 0.04483 | 0.01622 |
