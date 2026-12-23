"""Wartości oczekiwane rozszerzenia korpusu (AU-608) wyliczone z zamrożonych wycinków urzędowych odpowiedzi.

Czyste funkcje bez sieci i bez kodu aplikacji (Shapely/GEOS, EPSG:2180), zgodnie z
``docs/evaluation/ground_truth_protocol.md``. Reguły są zapisane przed porównaniem z aplikacją i nie są do niej
dopasowywane. Czego nie da się ustalić (nieudane żądanie, brak obiektów, limit usługi), ma status ``unknown`` i
``null`` — nigdy zero ani „brak ograniczenia”.

Adnotacje są **wykonane przez model, nie na ślepo i czekają na przegląd człowieka**; to nie jest ground truth
wyznaczone przez człowieka.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping, Sequence
from typing import Any

from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

# Przecięcie mniejsze niż ta powierzchnia (protokół §5) nie rozstrzyga o obecności: jest to styk.
BOUNDARY_AREA_SQM = 1.0
NMT_AREA_LIMIT_SQM = 100_000.0
STATUS_CODES = {"legalForce": "legal_force", "adoption": "project", "elaboration": "in_progress",
                "obsolete": "superseded"}

TOLERANCES = {
    "elevation_abs": {"unit": "metre", "value": 0.1},
    "geometry_area_abs": {"unit": "square_metre", "value": 0.05},
    "intersection_area_abs": {"unit": "square_metre", "value": 1.0},
    "share_abs": {"unit": "percentage_point", "value": 0.1},
}


def q(value: Any, unit: str) -> dict[str, Any]:
    return {"value": value, "unit": unit}


def _area(value: float | None) -> dict[str, Any]:
    return q(None if value is None else round(value, 3), "square_metre")


def _share(area: float | None, total: float) -> dict[str, Any]:
    return q(None if area is None else round(100.0 * area / total, 6), "percent")


def _geometry(item: Mapping[str, Any]) -> BaseGeometry | None:
    raw = item.get("geometry")
    if raw is None:
        return None
    geometry = shape(raw)
    return geometry if geometry.is_valid else geometry.buffer(0)


def geometry_section(parcel: BaseGeometry) -> dict[str, Any]:
    return {
        "status": "available",
        "method": "Pole i obwód obliczono w EPSG:2180 (Shapely) z wielokąta ULDK.",
        "values": {"area": _area(parcel.area), "perimeter": q(round(parcel.length, 3), "metre")},
    }


# --- POG / OUZ -------------------------------------------------------------------------------------------------


def _status_code(href: str | None) -> str | None:
    return STATUS_CODES.get((href or "").rstrip("/").rsplit("/", 1)[-1])


def _latest(items: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Jedna (najnowsza ``wersjaId``) wersja na parę (przestrzeń nazw, lokalny identyfikator)."""
    chosen: dict[tuple[str, str], Mapping[str, Any]] = {}
    for item in items:
        key = (str(item.get("przestrzenNazw") or item.get("plan")), str(item.get("lokalnyId") or item.get("id")))
        if key not in chosen or str(item.get("wersjaId")) > str(chosen[key].get("wersjaId")):
            chosen[key] = item
    return [chosen[key] for key in sorted(chosen)]


def pog_and_ouz(parcel: BaseGeometry, excerpt: Mapping[str, Any], listed_status: str | None) -> tuple[dict, dict, dict | None]:
    """(sekcja ``pog``, sekcja ``ouz``, obserwacja ``pog_ouz``) z wycinka WFS ``app-pog``."""
    unknown_ouz = {
        "status": "unknown",
        "method": "Bez zweryfikowanej geometrii stref i OUZ w WFS wynik pozostaje nieznany.",
        "values": {"intersection_area": _area(None), "relation": q("unknown", "class"), "share": q(None, "percent")},
    }

    def unknown_pog(reason: str) -> dict:
        return {"status": "unknown", "method": reason,
                "values": {"legal_status": q("unknown", "state"), "zone_count": q(None, "count"), "zones": []}}

    if excerpt["status"] != "ok":
        return (unknown_pog("Zapytanie WFS app-pog nie powiodło się; to nie jest dowód braku aktu."), unknown_ouz, None)
    zones = []
    slivers = 0
    statuses: set[str | None] = set()
    for item in _latest(excerpt["features"]["StrefaPlanistyczna"]):
        geometry = _geometry(item)
        if geometry is None:
            continue
        area = parcel.intersection(geometry).area
        if area < BOUNDARY_AREA_SQM:
            slivers += area > 0
            continue
        zones.append((str(item.get("lokalnyId")), item.get("symbol"), area))
        statuses.add(_status_code(item.get("status")))
    if not zones:
        listed = (
            f"wykaz RU wymienia akt gminy ze statusem „{listed_status}”" if listed_status
            else "wykaz RU nie wymienia aktu dla TERYT gminy"
        )
        return (unknown_pog(f"WFS nie zwrócił strefy przecinającej działkę; {listed}. Pusta odpowiedź nie dowodzi "
                            "braku aktu."), unknown_ouz, None)
    legal = statuses.pop() if len(statuses) == 1 else None
    pog = {
        "status": "available" if legal else "manual_review",
        "method": "Strefy z WFS app-pog przecięte z działką w EPSG:2180 (Shapely); status z kodu aktu w obiekcie. "
                  f"Śladów poniżej {BOUNDARY_AREA_SQM:g} m²: {slivers}.",
        "values": {
            "legal_status": q(legal or "unknown", "state"),
            "zone_count": q(len(zones), "count"),
            "zones": [{"area": _area(area), "local_id": q(local_id, "identifier"),
                       "share": _share(area, parcel.area), "symbol": q(symbol, "code")}
                      for local_id, symbol, area in zones],
        },
    }
    ouz_parts = [g for g in (_geometry(i) for i in _latest(excerpt["features"]["ObszarUzupelnieniaZabudowy"]))
                 if g is not None]
    ouz_area = parcel.intersection(unary_union(ouz_parts)).area if ouz_parts else 0.0
    share = 100.0 * ouz_area / parcel.area
    if ouz_area == 0:
        relation, status = "outside", "available"
    elif ouz_area < BOUNDARY_AREA_SQM:
        relation, status = "boundary", "manual_review"
    elif share >= 99.99:
        relation, status = "inside", "available"
    else:
        relation, status = "partial", "available"
    ouz = {
        "status": status,
        "method": "Suma obszarów uzupełnienia zabudowy z WFS app-pog przecięta z działką w EPSG:2180.",
        "values": {"intersection_area": _area(ouz_area), "relation": q(relation, "class"),
                   "share": q(round(share, 6), "percent")},
    }
    observation = {
        "legal_status": legal or "unknown",
        "ouz_area_sqm": round(ouz_area, 3),
        "ouz_share_pct": round(share, 6),
        "zones": [{"area_sqm": round(area, 3), "local_id": local_id, "share_pct": round(100 * area / parcel.area, 6),
                   "symbol": symbol} for local_id, symbol, area in zones],
    }
    return pog, ouz, observation


# --- ryzyka ----------------------------------------------------------------------------------------------------


def _risk_section(parcel: BaseGeometry, items: list[tuple[dict, BaseGeometry]], method: str) -> tuple[dict, list, list]:
    """Sekcja ryzyka z par (atrybuty, geometria); zwraca też obserwacje i listę styków."""
    found, observed, boundary = [], [], []
    for attributes, geometry in items:
        if not parcel.intersects(geometry):
            continue
        area = parcel.intersection(geometry).area
        if area < BOUNDARY_AREA_SQM:
            boundary.append({**attributes, "area_sqm": round(area, 6), "point": geometry.geom_type == "Point"})
            continue
        found.append((attributes, area))
    found.sort(key=lambda pair: (str(pair[0]), pair[1]))
    features = []
    for attributes, area in found:
        feature = {"area": _area(area), "share": _share(area, parcel.area), "severity": q(None, "class")}
        for key, value in attributes.items():
            feature[key] = q(value, "name" if key == "name" else "class")
        features.append(feature)
        observed.append({
            "area_ratio": round(area / parcel.area, 8), "intersection_area_sqm": round(area, 3),
            "name": attributes.get("name"), "probability_class": attributes.get("class"), "severity": None,
            "type": attributes.get("type", "flood"),
        })
    relation = "intersection" if found else "boundary" if boundary else "none"
    status = "manual_review" if relation == "boundary" else "available"
    values = {"feature_count": q(len(features), "count"), "features": features, "relation": q(relation, "class")}
    return {"status": status, "method": method, "values": values}, observed, boundary


def _unknown_risk(reason: str) -> dict:
    return {"status": "unknown", "method": reason,
            "values": {"feature_count": q(None, "count"), "features": [], "relation": q("unknown", "class")}}


def flood_section(parcel: BaseGeometry, excerpt: Mapping[str, Any]) -> tuple[dict, dict | None, list]:
    if excerpt["status"] != "ok":
        return _unknown_risk("Usługa ISOK nie dała pełnej odpowiedzi; to nie jest brak zagrożenia."), None, []
    items = []
    seen: set[str] = set()
    for item in excerpt["features"]:
        geometry = _geometry(item)
        if geometry is None or item.get("id") in seen:
            continue
        seen.add(item.get("id"))
        items.append(({"class": item.get("qualitativeLikelihood")}, geometry))
    section, observed, boundary = _risk_section(
        parcel, items, "Każdy obiekt HazardArea z WFS MZP/MRP przecięto osobno z działką w EPSG:2180; klasy mogą się "
                       "nakładać i nie są sumowane.")
    return section, {"status": "available", "count": len(observed), "features": observed}, boundary


def nature_section(parcel: BaseGeometry, excerpt: Mapping[str, Any]) -> tuple[dict, dict | None, list]:
    if excerpt["status"] != "ok":
        return (_unknown_risk("Nie wszystkie warstwy form ochrony GDOŚ odpowiedziały; wynik częściowy nie jest "
                              "„brakiem ochrony”."), None, [])
    grouped: dict[tuple[str, str], list[BaseGeometry]] = {}
    for item in excerpt["features"]:
        geometry = _geometry(item)
        if geometry is not None:
            grouped.setdefault((item["type"], str(item.get("nazwa"))), []).append(geometry)
    items = [({"type": kind, "name": name}, unary_union(parts)) for (kind, name), parts in sorted(grouped.items())]
    section, observed, boundary = _risk_section(
        parcel, items, "Każdą formę ochrony (typ i nazwa) z warstw WFS GDOŚ przecięto z działką w EPSG:2180; warstwy "
                       "informacyjne (korytarze, Ramsar, elektrownie) nie wchodzą do wartości oczekiwanej.")
    return section, {"status": "available", "count": len(observed), "features": observed}, boundary


# --- rzeźba ----------------------------------------------------------------------------------------------------


def parse_nmt(body: str | None) -> tuple[float | None, float | None, str | None]:
    """(min, max, powód braku). Sentinel 2500/0 i wiersz ``error`` to brak danych, nie teren płaski."""
    if body is None:
        return None, None, "brak odpowiedzi usługi"
    rows = dict(line.split("\t", 1) for line in body.splitlines() if "\t" in line)
    rows = {key.rstrip(":").strip().lower(): value.strip() for key, value in rows.items()}
    if "error" in rows:
        return None, None, "usługa zwróciła błąd: " + rows["error"]
    try:
        low, high = float(rows["hmin"]), float(rows["hmax"])
    except (KeyError, ValueError):
        return None, None, "odpowiedź bez wysokości"
    if low > high:
        return None, None, "brak pokrycia danymi wysokościowymi"
    return low, high, None


def terrain_section(parcel: BaseGeometry, excerpt: Mapping[str, Any]) -> tuple[dict, dict]:
    low, high, reason = parse_nmt(excerpt.get("body"))
    status = excerpt["requests"][0]["status"]
    if status != 200:
        reason = f"żądanie nie powiodło się (HTTP {status}; 414 i brak odpowiedzi oznaczają zbyt długi adres z wielokątem)"
    if parcel.area > NMT_AREA_LIMIT_SQM:
        low = high = None
        reason = f"działka przekracza limit usługi {NMT_AREA_LIMIT_SQM:.0f} m²"
    if low is None or high is None:
        return ({"status": "unknown", "method": f"NMT: {reason}.",
                 "values": {"class": q("unknown", "class"), "maximum": q(None, "metre_above_sea_level"),
                            "minimum": q(None, "metre_above_sea_level"), "relief": q(None, "metre")}},
                {"status": "unknown", "error": reason})
    relief = round(high - low, 3)
    kind = "flat" if relief <= 2.0 else "moderate" if relief <= 10.0 else "relief"
    return ({"status": "available", "method": "Minimum i maksimum z usługi NMT GetMinMaxByPolygon; deniwelacja i klasa "
                                              "policzone z nich.",
             "values": {"class": q(kind, "class"), "maximum": q(high, "metre_above_sea_level"),
                        "minimum": q(low, "metre_above_sea_level"), "relief": q(relief, "metre")}},
            {"status": "available", "min_elevation_m": low, "max_elevation_m": high, "relief_m": relief,
             "warnings": []})


# --- MPZP (KIMPZP GetFeatureInfo) ------------------------------------------------------------------------------


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _links(fragment: str) -> list[str]:
    return [html.unescape(value) for value in re.findall(r"href=[\"']([^\"']+)[\"']", fragment)]


def kimpzp_response(body: str) -> tuple[str, str, list[dict[str, str | None]]]:
    """(format odpowiedzi, wynik, akty) dla jednej odpowiedzi ``GetFeatureInfo``.

    Wynik: ``acts`` (odpowiedź wymienia plan), ``none`` (jawne „brak wyniku” gminy), ``not_served`` (brak serwisu),
    ``source_error`` (błąd serwera gminy przekazany przez KIMPZP), ``empty`` albo ``unrecognised``. Tylko ``acts``
    jest wiedzą o planie; żadna z pozostałych nie dowodzi braku planu.
    """
    acts: list[dict[str, str | None]] = []
    heading = r"Obowi?ązujące MPZP</b>"  # źródło pisze także „Obowązujące” (literówka usługi)
    if re.search(heading, body):
        for block in re.split(heading, body)[1:]:
            number = re.search(r"Nr uchwały:\s*</b>\s*</td>\s*<td[^>]*>(.*?)</td>", block, re.S)
            link = re.search(r"<a[^>]*href=['\"]([^'\"]+)['\"][^>]*>\s*Tekst uchwały", block, re.S)
            if number:
                acts.append({"plan_id": _text(number.group(1)) or None,
                             "document_url": link.group(1) if link else None})
        return "tabela_obowiazujace_mpzp", "acts" if acts else "unrecognised", acts
    if "app.AktPlanowaniaPrzestrzennego.MPZP" in body:
        rows = re.findall(r"<tr>(.*?)</tr>", body, re.S)
        header: list[str] = []
        for row in rows:
            names = [_text(cell) for cell in re.findall(r"<th[^>]*>(.*?)</th>", row, re.S)]
            if names:
                header = names
                continue
            record = dict(zip(header, [_text(cell) for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)],
                              strict=False))
            if not record.get("status_href", "").endswith("legalForce"):
                continue
            number = re.search(r"(?:Uchwała|uchwała)\s+(?:[Nn]r\.?\s+)?([0-9IVXLCDM][\w./-]*)", record.get("tytul", ""))
            link = record.get("dokumentUchwalajacy_href", "")
            acts.append({"plan_id": number.group(1) if number else None,
                         "document_url": link if link.startswith("http") else None})
        return "tabela_app_featureinfo", "acts" if acts else "unrecognised", acts
    if "Poziom informatyzacji" in body:
        for table in re.findall(r"<table>(.*?)</table>", body, re.S):
            number = re.search(r">Uchwała</th>\s*<td[^>]*>(.*?)</td>", table, re.S)
            content = re.search(r">Treść uchwały</th>\s*<td[^>]*>(.*?)</td>", table, re.S)
            if number:
                links = _links(content.group(1)) if content else []
                acts.append({"plan_id": _text(number.group(1)) or None, "document_url": links[0] if links else None,
                             "level": "vector" if "wektorowy" in table else None})
        return "karta_vmpzp", "acts" if acts else "unrecognised", acts
    text = _text(re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", body, flags=re.S))
    if not text:
        return "pusta_odpowiedz", "empty", []
    if text.endswith("brak wyniku dla wskazanego obszaru"):
        return "komunikat_brak_wyniku", "none", []
    if text == "brak serwisu dla wskazanego obszaru":
        return "komunikat_brak_serwisu", "not_served", []
    if "WMS server error" in text or "can not be empty" in text:
        return "blad_serwera_gminy", "source_error", []
    return "nierozpoznany", "unrecognised", []


def mpzp_section(excerpt: Mapping[str, Any]) -> tuple[dict, dict | None, list[str], list[str]]:
    """(sekcja ``mpzp``, obserwacja ``mpzp_discovery``, formaty odpowiedzi, wyniki odpowiedzi)."""
    formats: set[str] = set()
    outcomes: set[str] = set()
    acts: dict[tuple[str | None, str | None], dict] = {}
    for point in excerpt["points"]:
        if point["body"] is None:
            outcomes.add("request_failed")
            continue
        kind, outcome, found = kimpzp_response(point["body"])
        formats.add(kind)
        outcomes.add(outcome)
        for act in found:
            acts[(act["plan_id"], act["document_url"])] = act
    ordered = [acts[key] for key in sorted(acts, key=lambda key: (str(key[0]), str(key[1])))]
    if not ordered:
        section = {
            "status": "unknown",
            "method": "Żadna odpowiedź KIMPZP w punktach działki nie wymieniła planu (wyniki: "
                      f"{', '.join(sorted(outcomes))}). To nie jest dowód braku MPZP.",
            "values": {"document_url": q(None, "url"), "mode": q("unknown", "class"),
                       "plan_id": q(None, "identifier"), "zone_count": q(None, "count"), "zones": []},
        }
        return section, None, sorted(formats), sorted(outcomes)
    single = ordered[0] if len(ordered) == 1 else None
    vector = all(act.get("level") == "vector" for act in ordered)
    section = {
        "status": "manual_review",
        "method": "Odczyt odpowiedzi KIMPZP GetFeatureInfo (warstwa plany_granice) w punktach działki; tylko "
                  "discovery — symbole stref i udziały wymagają uchwały i rysunku. Przy wielu aktach żaden nie jest "
                  "wybierany.",
        "values": {
            "document_url": q(single["document_url"] if single else None, "url"),
            "mode": q("vector_discovery" if vector else "unknown", "class"),
            "plan_id": q(single["plan_id"] if single else None, "identifier"),
            "zone_count": q(None, "count"),
            "zones": [],
            "acts": [{"plan_id": q(act["plan_id"], "identifier"), "document_url": q(act["document_url"], "url")}
                     for act in ordered],
        },
    }
    observation = {
        "status": "found", "brak_wektorow": False, "candidate_zone_symbols": [],
        "mode": section["values"]["mode"]["value"],
        "plan_id": single["plan_id"] if single else None,
        "uchwala_url": single["document_url"] if single else None,
    }
    return section, observation, sorted(formats), sorted(outcomes)


# --- cały przypadek --------------------------------------------------------------------------------------------


def derive_case(excerpt: Mapping[str, Any], parcel: BaseGeometry) -> dict[str, Any]:
    """Sekcje ``expected``, obserwacje i fakty pomocnicze jednego przypadku z jego wycinka."""
    pog, ouz, pog_observation = pog_and_ouz(parcel, excerpt["ru_pog"], excerpt["ru_listing"]["status"])
    flood, flood_observation, flood_boundary = flood_section(parcel, excerpt["isok"])
    nature, nature_observation, nature_boundary = nature_section(parcel, excerpt["gdos"])
    mpzp, mpzp_observation, formats, outcomes = mpzp_section(excerpt["kimpzp"])
    terrain, terrain_observation = terrain_section(parcel, excerpt["nmt"])
    return {
        "expected": {"geometry": geometry_section(parcel), "pog": pog, "ouz": ouz, "mpzp": mpzp, "flood": flood,
                     "nature": nature, "terrain": terrain},
        "observations": {"gdos": nature_observation, "isok": flood_observation, "krakow_mpzp_derived": None,
                         "mpzp_discovery": mpzp_observation, "nmt": terrain_observation, "pog_ouz": pog_observation},
        "kimpzp_formats": formats,
        "kimpzp_outcomes": outcomes,
        "boundary_touches": {"flood": flood_boundary, "nature": nature_boundary},
    }
