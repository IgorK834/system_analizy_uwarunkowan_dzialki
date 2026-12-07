"""Losowanie operatu zbioru ślepego v2 (MP-01) na odpowiedziach WFS udawanych lokalnie — bez sieci."""

from __future__ import annotations

import json
import random
from collections import Counter
from collections.abc import Mapping
from pathlib import Path

import pytest

from scripts import sample_mpzp_blind_corpus as sampler

APP = "https://www.gov.pl/static/zagospodarowanieprzestrzenne/schemas/app/3.0"
HEAD = (
    '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" '
    f'xmlns:app-mpzp="{APP}" xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:gmd="http://www.isotc211.org/2005/gmd" '
    'xmlns:gco="http://www.isotc211.org/2005/gco" numberMatched="{matched}">'
)


def act_xml(teryt: str, local: str, *, title: str = "Plan", year: int = 2010, status: str = "legalForce",
            doc: str | None = "UCH", plan: str = sampler.PLAN_TYPE_LOCAL) -> str:
    ns = f"PL.ZIPPZP.1/{teryt}-MPZP"
    document = f'<app-mpzp:dokumentUchwalajacy xlink:href="https://www.gov.pl/zagospodarowanieprzestrzenne/app/DokumentFormalny/{ns}/{local}_{doc}\n"/>' if doc else ""
    return (
        f'<wfs:member><app-mpzp:AktPlanowaniaPrzestrzennego gml:id="x_{local}">'
        f"<app-mpzp:idIIP><app-mpzp:Identyfikator><app-mpzp:przestrzenNazw>{ns}</app-mpzp:przestrzenNazw>"
        f"<app-mpzp:lokalnyId>{local}\n</app-mpzp:lokalnyId></app-mpzp:Identyfikator></app-mpzp:idIIP>"
        f"<app-mpzp:tytul>{title}\n</app-mpzp:tytul>"
        f'<app-mpzp:typPlanu xlink:href="https://x/codelist/{plan}"/>'
        f'<app-mpzp:status xlink:href="http://inspire/ProcessStepGeneralValue/{status}"/>'
        f"<app-mpzp:obowiazujeOd>{year}-05-01</app-mpzp:obowiazujeOd>{document}"
        "</app-mpzp:AktPlanowaniaPrzestrzennego></wfs:member>"
    )


def doc_xml(teryt: str, local: str, *, number: str, gml_id: str | None = None, url: str = "https://bip.example.pl/a.pdf", organ: str = "Rada Gminy X",
            title: str = "UCHWAŁA z dnia 3 marca 2010 r.") -> str:
    gml_id = gml_id or f"PL.ZIPPZP.1_{teryt}-MPZP_{local}_UCH"
    return (
        f'<wfs:member><app-mpzp:DokumentFormalny gml:id="{gml_id}"><app-mpzp:tytul>{title}</app-mpzp:tytul>'
        f"<app-mpzp:numerIdentyfikacyjny>{number}</app-mpzp:numerIdentyfikacyjny>"
        f"<app-mpzp:organUstanawiajacy>{organ}</app-mpzp:organUstanawiajacy><app-mpzp:lacze>{url}</app-mpzp:lacze>"
        "</app-mpzp:DokumentFormalny></wfs:member>"
    )


def test_teryt_year_band_size_and_extension() -> None:
    assert sampler.teryt_from_namespace("PL.ZIPPZP.3953/280703-MPZP") == "280703"
    assert sampler.teryt_from_namespace("PL.ZIPPZP.3953/2807032-MPZP") == "280703"
    assert sampler.teryt_from_namespace("PL.ZIPPZP.3953/POG") is None
    assert sampler.size_class("126101") == sampler.SIZE_CLASSES[0]
    assert sampler.size_class("280703") == sampler.SIZE_CLASSES[1]
    assert [sampler.year_band(y) for y in (1999, 2004, 2015, 2016, None)] == ["przed 2004", "2004-2015", "2004-2015", "po 2015", ""]
    assert sampler.resolution_year("UCHWAŁA NR X z dnia 26 listopada 1996 r.", "", "2020-01-01") == 1996
    assert sampler.resolution_year("bez daty", "XXV/213/05", "2020-01-01") == 2005
    assert sampler.resolution_year("bez daty", "XXV/213/1998", "2020-01-01") == 1998
    assert sampler.resolution_year("", "", "2012-01-06") == 2012
    assert sampler.url_extension("https://a.pl/x/Plan.PDF?id=3") == "pdf"
    assert sampler.url_extension("https://a.pl/download?id=3") == ""


def test_allocation_is_sqrt_proportional_and_exact() -> None:
    sizes = {"a": 900, "b": 100, "c": 4, "d": 0}
    allocation = sampler.allocate_sqrt(sizes, 30)
    assert sum(allocation.values()) == 30
    assert "d" not in allocation
    assert allocation["a"] > allocation["b"] > allocation["c"] >= 1
    assert allocation["a"] < 900 / 1004 * 30  # mniej niż proporcjonalnie do liczebności
    assert sampler.allocate_sqrt({"a": 2, "b": 50}, 100) == {"a": 2, "b": 50}  # nie więcej niż w warstwie


def test_draw_is_seeded_and_without_replacement() -> None:
    first = sampler.draw_indices(500, 12, random.Random(7))
    assert first == sampler.draw_indices(500, 12, random.Random(7))
    assert len(set(first)) == 12 and all(0 <= i < 500 for i in first)
    assert first != sampler.draw_indices(500, 12, random.Random(8))
    assert sorted(sampler.draw_indices(3, 10, random.Random(1))) == [0, 1, 2]


@pytest.mark.parametrize(
    ("teryt", "text", "expected"),
    [
        ("126101", "plan", "Kraków"),
        ("280000", "Miejscowy plan miasta Szczytno", "Szczytno"),
        ("300000", "uchwała Rady Miejskiej w Ostrowie Wielkopolskim", ""),  # odmiana nie jest wykrywana: opisane w protokole
        ("300000", "Gmina Raszków", "Raszków"),
        ("100000", "Gmina Zgierz", ""),
        ("100000", "Łódź - plan", "Łódź"),
        ("100000", "Piszczac", ""),  # „Pisz” nie jest podciągiem nazwy
    ],
)
def test_exclusion_by_teryt_or_name(teryt: str, text: str, expected: str) -> None:
    reason = sampler.excluded_reason(teryt, text)
    assert (expected in reason) if expected else reason == ""


def test_parse_acts_documents_and_candidate_rejections() -> None:
    xml = (HEAD.format(matched=3) + act_xml("280703", "A1", title="Plan Iława", year=2005)
           + act_xml("280703", "A2", status="notInForce") + act_xml("280703", "A3", doc=None) + "</wfs:FeatureCollection>").encode()
    acts, matched = sampler.parse_acts(xml)
    assert matched == 3 and len(acts) == 3
    assert acts[0]["local_id"] == "A1" and acts[0]["document_path"].endswith("A1_UCH")  # białe znaki wycięte
    documents = sampler.parse_documents((HEAD.format(matched=1) + doc_xml("280703", "A1", number="X/1/2005") + "</wfs:FeatureCollection>").encode())
    good = sampler.build_candidate(acts[0], documents, {"280703": 12000})
    assert good.selection == "" and good.voivodeship == "warmińsko-mazurskie" and good.population == 12000
    assert good.resolution_year == 2010 and good.year_band == "2004-2015"  # rok z tytułu dokumentu
    assert sampler.build_candidate(acts[1], documents, {}).reason.startswith("akt nie jest obowiązujący")
    assert sampler.build_candidate(acts[2], documents, {}).reason == "akt bez dokumentu uchwalającego"
    no_link = {k: {**v, "url": ""} for k, v in documents.items()}
    assert sampler.build_candidate(acts[0], no_link, {}).reason == "dokument bez łącza http(s)"
    other_plan = sampler.parse_acts((HEAD.format(matched=1) + act_xml("280703", "A9", plan="studium") + "</wfs:FeatureCollection>").encode())[0][0]
    assert "nie jest miejscowym planem" in sampler.build_candidate(other_plan, documents, {}).reason


def test_service_exception_is_an_error() -> None:
    body = b'<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1"><ows:Exception><ows:ExceptionText>zle</ows:ExceptionText></ows:Exception></ows:ExceptionReport>'
    with pytest.raises(RuntimeError, match="zle"):
        sampler.parse_acts(body)
    with pytest.raises(RuntimeError, match="zle"):
        sampler.parse_documents(body)


def _candidate(order: int, teryt: str, band_year: int, doc: str | None = None, size_teryt_override: str | None = None) -> sampler.Candidate:
    acts, _ = sampler.parse_acts((HEAD.format(matched=1) + act_xml(teryt, f"L{order}", year=band_year) + "</wfs:FeatureCollection>").encode())
    documents = sampler.parse_documents(
        (HEAD.format(matched=1) + doc_xml(teryt, f"L{order}", number=f"I/{order}/{band_year}", title="x") + "</wfs:FeatureCollection>").encode()
    )
    candidate = sampler.build_candidate(acts[0], documents, {})
    candidate.draw_order = order
    if doc:
        candidate.document_gml_id = doc
    return candidate


def test_selection_respects_limits_and_keeps_order() -> None:
    pool = [_candidate(i, f"{10 + (i % 4) * 2:02d}0{i % 7 + 1}01", 1990 + 5 * (i % 6)) for i in range(40)]
    # dwa pierwsze z tej samej gminy i tego samego dokumentu
    pool[1].teryt6, pool[1].document_gml_id = pool[0].teryt6, pool[0].document_gml_id
    sampler.select_candidates(pool, 10, per_gmina=2, voivodeship_share=0.5, band_share=0.5)
    selected = [c for c in pool if c.selection == "selected"]
    assert len(selected) == 10
    assert pool[1].selection == "reserve" and pool[1].reason == "ten sam dokument już wybrany"
    assert max(Counter(c.teryt6 for c in selected).values()) <= 2
    assert max(Counter(c.voivodeship_code for c in selected).values()) <= 5
    assert max(Counter(c.year_band for c in selected).values()) <= 5
    assert [c.draw_order for c in selected] == sorted(c.draw_order for c in selected)
    assert all(c.selection in {"selected", "reserve"} for c in pool)


def test_end_to_end_with_fake_service_is_deterministic_and_counts_requests(tmp_path: Path) -> None:
    voivodeships = list(sampler.VOIVODESHIPS)[:4]
    population = {code: 40 + 20 * i for i, code in enumerate(voivodeships)}
    requests: list[Mapping[str, str]] = []

    def teryt_for(code: str, index: int) -> str:
        return f"{code}{index % 9 + 1:02d}{index % 5 + 1:02d}"

    def fake(params: Mapping[str, str]) -> bytes:
        requests.append(params)
        if params["typeNames"] == sampler.TYPE_DOCUMENT:
            ids = params["resourceId"].split(",")
            body = "".join(doc_xml("", "", number="I/1/2001", gml_id=i) for i in ids)
            return (HEAD.format(matched=len(ids)) + body + "</wfs:FeatureCollection>").encode()
        code = params["filter"].split("<fes:Literal>*/")[1][:2]
        matched = population.get(code, 0)
        if params.get("resultType") == "hits":
            return HEAD.format(matched=matched).encode() + b"</wfs:FeatureCollection>"
        index = int(params["startIndex"])
        return (HEAD.format(matched=matched) + act_xml(teryt_for(code, index), f"{code}_{index}", year=1995 + (index % 4) * 8)
                + "</wfs:FeatureCollection>").encode()

    def run() -> dict:
        requests.clear()
        return sampler.run_sampling(fake, seed=5, candidates_target=12, oversample=2.0, population={})

    first = run()
    hits = [r for r in requests if r.get("resultType") == "hits"]
    assert len(hits) == len(sampler.VOIVODESHIPS)
    assert len(requests) <= 16 + 24 + 4
    assert sum(first["draws_by_voivodeship"].values()) == 24
    second = run()
    assert [(c.act_gml_id, c.selection) for c in first["candidates"]] == [(c.act_gml_id, c.selection) for c in second["candidates"]]
    selected = [c for c in first["candidates"] if c.selection == "selected"]
    assert 0 < len(selected) <= 12
    assert all(c.design_weight > 0 for c in selected)

    metadata = {"seed": 5, "limitations": list(sampler.LIMITATIONS)}
    json_path, csv_path = sampler.write_outputs(tmp_path / "out", metadata, first["candidates"])
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["summary"]["selected"] == len(selected)
    assert csv_path.read_text(encoding="utf-8").splitlines()[0].startswith("selection,reason")


def test_request_budget_is_enforced() -> None:
    client = sampler.WfsClient(max_requests=0)
    with pytest.raises(sampler.RequestBudgetExceeded):
        client.get({"typeNames": sampler.TYPE_ACT})


class _FakeResponse:
    status = 200

    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_client_retries_transient_errors_and_counts_every_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    import http.client

    calls = {"n": 0}

    def flaky(request: object, timeout: float) -> _FakeResponse:
        calls["n"] += 1
        if calls["n"] < 3:
            raise http.client.RemoteDisconnected("zerwane")
        return _FakeResponse(b"<ok/>")

    monkeypatch.setattr(sampler.urllib.request, "urlopen", flaky)
    client = sampler.WfsClient(max_requests=10, pause=0.0)
    assert client.get({"typeNames": sampler.TYPE_ACT}) == b"<ok/>"
    assert [entry.get("error") for entry in client.requests] == ["RemoteDisconnected", "RemoteDisconnected", None]

    calls["n"] = -100  # zawsze błąd
    tight = sampler.WfsClient(max_requests=2, pause=0.0)
    with pytest.raises(sampler.RequestBudgetExceeded):
        tight.get({"typeNames": sampler.TYPE_ACT})


def test_certificate_error_is_never_bypassed(monkeypatch: pytest.MonkeyPatch) -> None:
    import ssl
    import urllib.error

    def bad_certificate(request: object, timeout: float) -> _FakeResponse:
        raise urllib.error.URLError(ssl.SSLCertVerificationError("self-signed certificate"))

    monkeypatch.setattr(sampler.urllib.request, "urlopen", bad_certificate)
    client = sampler.WfsClient(max_requests=10, pause=0.0)
    with pytest.raises(urllib.error.URLError):
        client.get({"typeNames": sampler.TYPE_ACT})
    assert client.requests == []
