"""Parowanie obiektów ryzyka w ewaluatorze po atrybutach tożsamości (#359). Dane syntetyczne."""

from scripts.evaluate_reference_corpus import _risk_errors, _risk_rows

CASE = {"case_id": "synthetic", "tolerances": {"intersection_area_abs": {"value": 1.0}, "share_abs": {"value": 0.1}}}


def _nature(area: float, name: str | None, kind: str = "rezerwat_przyrody", *, actual: bool = False) -> dict:
    feature = {"area": area, "share": area / 10, "severity": None, "type": kind}
    # Strona faktyczna nosi nazwę w ``class``, oczekiwana w ``name``.
    feature["class" if actual else "name"] = name
    return feature


def _section(*features: dict) -> dict:
    return {"values": {"features": list(features)}}


def _rows(expected: dict, actual: dict) -> dict[str, str]:
    rows = _risk_rows(CASE, "nature", expected["values"], actual["values"], set())
    return {row["field"]: row["verdict"] for row in rows}


def test_named_object_pairs_by_name_not_with_an_unnamed_one() -> None:
    expected = _section(_nature(26.0, "Rezerwat A"))
    actual = _section(_nature(0.0, None, "pomnik_przyrody", actual=True), _nature(26.0, "Rezerwat A", actual=True))

    assert _risk_errors(expected, actual) == ([0.0], [0.0])
    rows = _rows(expected, actual)
    assert rows["features[Rezerwat A].area"] == "match"
    assert "features[None].presence" in rows  # nadmiarowy obiekt bez nazwy ma własny wiersz


def test_type_separates_objects_with_the_same_name() -> None:
    expected = _section(_nature(10.0, "Puszcza", "natura2000"), _nature(90.0, "Puszcza", "park_narodowy"))
    actual = _section(
        _nature(10.0, "Puszcza", "park_narodowy", actual=True), _nature(90.0, "Puszcza", "natura2000", actual=True)
    )

    # Parę wyznacza rodzaj, a nie najbliższe pole — błąd pozostaje widoczny.
    assert _risk_errors(expected, actual)[0] == [80.0, 80.0]
    assert _rows(expected, actual)["features[Puszcza|natura2000].area"] == "mismatch"


def test_wrong_type_of_the_only_object_with_that_name_stays_visible() -> None:
    expected = _section(_nature(10.0, "A", "rezerwat_przyrody"))
    actual = _section(_nature(12.0, "A", "park_narodowy", actual=True))

    assert _risk_errors(expected, actual)[0] == [2.0]
    assert _rows(expected, actual)["features[A].type"] == "mismatch"


def test_two_candidates_are_ambiguous_even_when_one_area_fits() -> None:
    expected = _section(_nature(50.0, "A", "natura2000"))
    actual = _section(_nature(50.0, "A", "natura2000", actual=True), _nature(7.0, "A", "natura2000", actual=True))

    assert _risk_errors(expected, actual) == ([], [])
    assert _rows(expected, actual) == {
        "features[A].pairing": "ambiguous_excluded",
        "features[A].count": "mismatch",
    }


def test_ambiguous_group_of_equal_size_still_reports_wrong_areas() -> None:
    flood = [{"area": 10.0, "class": "Q 1%"}, {"area": 20.0, "class": "Q 1%"}]
    same = [{"area": 20.0, "class": "Q 1%", "type": "flood"}, {"area": 10.0, "class": "Q 1%", "type": "flood"}]
    wrong = [{"area": 20.0, "class": "Q 1%", "type": "flood"}, {"area": 99.0, "class": "Q 1%", "type": "flood"}]

    assert _rows(_section(*flood), _section(*same))["features[Q 1%].areas"] == "match"
    assert _rows(_section(*flood), _section(*wrong))["features[Q 1%].areas"] == "mismatch"
    assert _risk_errors(_section(*flood), _section(*wrong)) == ([], [])


def test_case_level_ambiguity_still_excludes_group_rows() -> None:
    expected = _section(_nature(5.0, "A"))
    actual = _section(_nature(5.0, "A", actual=True), _nature(5.0, "A", actual=True))

    rows = _risk_rows(CASE, "nature", expected["values"], actual["values"], {"nature.features"})

    assert {row["verdict"] for row in rows} == {"ambiguous_excluded"}


def test_boundary_touch_does_not_make_the_only_intersecting_candidate_ambiguous() -> None:
    expected = _section({"area": 41.0, "class": "Q 1%"})
    actual = _section(
        {"area": 40.0, "class": "Q 1%", "touches_boundary": False},
        {"area": 0.0, "class": "Q 1%", "touches_boundary": True},
    )

    assert _risk_errors(expected, actual)[0] == [1.0]
    assert _rows(expected, actual)["features[Q 1%|styk].presence"] == "unexpected_actual"
