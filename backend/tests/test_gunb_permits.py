"""BK-804: import i odczyt pozwoleń z plików zbiorczych GUNB RWDZ.

Kontrakt jest testowany na zamrożonych próbkach rzeczywistych plików z 2026-11-05 (``tests/fixtures/source_contracts/gunb``,
Małopolska + zgłoszenia 2022+, **wszystkie kolumny spoza listy dozwolonej opróżnione** — bez inwestora, projektanta i tekstu
wolnego). Część testów używa bazy (PostGIS w kontenerze testowym, migracja 045); zwykły CI nie wymaga internetu.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db.session import SessionLocal
from app.modules.analysis.application.permits import PermitStoreError, analyze_permits
from app.modules.analysis.infrastructure.permits import SqlPermitSource
from app.modules.imports.application.gunb_import import (
    MAX_COMPRESSION_RATIO,
    LocalFile,
    PermitImportError,
    RemoteFile,
    StoredPartition,
    import_partition,
    iter_rows,
)
from app.modules.imports.domain.gunb_permits import (
    CSV_DELIMITER,
    DECISION_STATUS,
    FREE_TEXT_COLUMNS,
    PARSER_VERSION,
    PERSONAL_COLUMNS,
    ParseStats,
    PermitContractError,
    PermitRow,
    all_partitions,
    decision_partition_for_parcel,
    header_index,
    parcel_identifier,
    parse_date,
    parse_row,
    parse_volume,
    partition_by_key,
)
from app.modules.imports.infrastructure.gunb_files import HttpPermitFileSource, SqlPermitRepository
from app.services.permits import build_permits_result

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "source_contracts" / "gunb"
KRAKOW_UNIT = "126101_1"


def read_fixture(name: str) -> tuple[list[str], list[list[str]]]:
    with open(FIXTURES / name, encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=CSV_DELIMITER)
        header = next(reader)
        return header, list(reader)


def zip_fixture(tmp_path: Path, name: str, target: str = "file.zip", member: str = "wynik.csv") -> Path:
    path = tmp_path / target
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, (FIXTURES / name).read_bytes())
    return path


def parse_all(kind: str, name: str) -> tuple[list[PermitRow], ParseStats]:
    header, rows = read_fixture(name)
    index = header_index(kind, header)
    stats = ParseStats()
    parsed = [row for raw in rows if (row := parse_row(kind, index, raw, stats)) is not None]
    return parsed, stats


# --- kontrakt CSV i minimalizacja danych -----------------------------------------------------------------------------------


def test_partitions_cover_16_voivodeships_and_two_notification_files() -> None:
    specs = all_partitions()
    assert len(specs) == 18 and len({s.key for s in specs}) == 18
    assert all(len(s.key) <= 16 for s in specs)  # import_partitions.teryt jest varchar(16)
    decisions = [s for s in specs if s.kind == "decision"]
    assert sorted(s.voivodeship_teryt or "" for s in decisions) == [f"{n:02d}" for n in range(2, 34, 2)]
    assert partition_by_key("woj-12").file_name == "wynik_malopolskie.zip" and partition_by_key("woj-12").url_path == "pliki_pobranie/wynik_malopolskie.zip"
    assert {s.file_name for s in specs if s.kind == "notification"} == {"wynik_zgloszenia_2016_2021.zip", "wynik_zgloszenia_2022_up.zip"}
    with pytest.raises(KeyError):
        partition_by_key("woj-99")
    assert decision_partition_for_parcel("126101_1.0001.5/2") == "woj-12" and decision_partition_for_parcel("zły") is None


def test_header_index_reads_only_allowlisted_columns_and_takes_the_first_duplicate() -> None:
    header, _ = read_fixture("decisions_sample.csv")
    assert header.count("cecha") == 2  # kontrakt rzeczywistego pliku: dwie kolumny o tej samej nazwie
    index = header_index("decision", header)
    assert not set(index) & set(PERSONAL_COLUMNS) and not set(index) & set(FREE_TEXT_COLUMNS)
    assert index["numer_gunb"] == header.index("numer_gunb")
    nheader, _ = read_fixture("notifications_sample.csv")
    assert not set(header_index("notification", nheader)) & set(PERSONAL_COLUMNS)


def test_a_file_without_a_required_column_is_a_contract_error_not_a_guess() -> None:
    header, _ = read_fixture("decisions_sample.csv")
    broken = [name for name in header if name != "numer_dzialki"]
    with pytest.raises(PermitContractError, match="numer_dzialki"):
        header_index("decision", broken)
    with pytest.raises(ValueError):
        header_index("application", header)


def test_decision_fixture_rows_are_normalised_without_personal_fields() -> None:
    rows, stats = parse_all("decision", "decisions_sample.csv")
    assert stats.rows_read == 164 and stats.rows_kept == len(rows) >= 160
    assert all(r.status == DECISION_STATUS == "registered" and r.document_kind == "decision" for r in rows)
    assert all(r.decision_date is not None and r.parcel_identifier.count(".") == 2 for r in rows)
    assert {r.category for r in rows if r.category} <= {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX", "XXI", "XXII", "XXIII", "XXIV", "XXV", "XXVI", "XXVII", "XXVIII", "XXIX", "XXX"}
    krakow = [r for r in rows if r.parcel_identifier.startswith(KRAKOW_UNIT)]
    assert len(krakow) >= 10
    assert not set(PermitRow.__dataclass_fields__) & {"investor", "designer", "name", "address", "street"}


def test_notification_fixture_rows_get_the_state_from_the_file_and_keep_decision_date_empty() -> None:
    rows, stats = parse_all("notification", "notifications_sample.csv")
    assert stats.rows_kept == len(rows) >= 140
    assert all(r.status == "no_objection" and r.decision_date is None and r.filed_date is not None for r in rows)
    assert all(r.document_kind == "notification" and r.project_type is None for r in rows)


def test_personal_and_free_text_values_never_reach_the_normalised_row() -> None:
    header, _ = read_fixture("decisions_sample.csv")
    values = {name: "x" for name in header}
    values.update(
        numer_gunb="ST-MA-KR/WNIOSEK/1/2026", nazwa_organu="Prezydent Miasta Krakowa", data_wydania_decyzji="2026-03-02 00:00:00",
        data_wplywu_wniosku="2026-01-02 00:00:00", kategoria="I", jednosta_numer_ew="126101_1", obreb_numer="0001", numer_dzialki="12/3",
        nazwa_zamierzenia_bud="budowa nowego/nowych obiektów budowlanych", rodzaj_inwestycji="Budynek mieszkalny jednorodzinny",
        nazwa_inwestor="INWESTOR-SENTINEL", projektant_nazwisko="PROJEKTANT-SENTINEL", projektant_imie="IMIE-SENTINEL",
        projektant_numer_uprawnien="UPR-SENTINEL", nazwa_zam_budowlanego="TEKST-WOLNY-SENTINEL", ulica="ULICA-SENTINEL", kubatura="402,5",
    )
    row = [values[name] for name in header]
    parsed = parse_row("decision", header_index("decision", header), row, ParseStats())
    assert parsed is not None
    dumped = repr(parsed)
    for sentinel in ("INWESTOR-SENTINEL", "PROJEKTANT-SENTINEL", "IMIE-SENTINEL", "UPR-SENTINEL", "TEKST-WOLNY-SENTINEL", "ULICA-SENTINEL"):
        assert sentinel not in dumped
    assert parsed.parcel_identifier == "126101_1.0001.12/3" and parsed.volume_m3 == 402.5 and parsed.scope == "budowa nowego/nowych obiektów budowlanych"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"numer_dzialki": ""}, "no_parcel_reference"),
        ({"obreb_numer": ""}, "no_parcel_reference"),
        ({"numer_dzialki": "12 3"}, "invalid_parcel_identifier"),
        ({"jednosta_numer_ew": "XYZ"}, "invalid_parcel_identifier"),
        ({"numer_gunb": ""}, "no_document_id"),
        ({"data_wydania_decyzji": ""}, "no_document_date"),
        ({"data_wydania_decyzji": "wczoraj"}, "no_document_date"),
    ],
)
def test_rows_that_cannot_be_trusted_are_rejected_with_a_reason(change: dict[str, str], reason: str) -> None:
    header, rows = read_fixture("decisions_sample.csv")
    index = header_index("decision", header)
    template = next(r for r in rows if r[header.index("jednosta_numer_ew")] and r[header.index("kategoria")])
    row = list(template)
    for column, value in change.items():
        row[header.index(column)] = value
    stats = ParseStats()
    assert parse_row("decision", index, row, stats) is None
    assert stats.rejected == {reason: 1} and stats.rows_kept == 0


def test_unknown_notification_state_and_vocabulary_are_not_guessed() -> None:
    header, rows = read_fixture("notifications_sample.csv")
    index = header_index("notification", header)
    row = list(rows[0])
    row[header.index("stan")] = "Zupełnie nowy stan"
    stats = ParseStats()
    assert parse_row("notification", index, row, stats) is None and stats.rejected == {"unknown_notification_state": 1}
    row = list(rows[0])
    row[header.index("rodzaj_zam_budowlanego")] = "coś spoza słownika"
    row[header.index("kategoria")] = "XL"
    stats = ParseStats()
    parsed = parse_row("notification", index, row, stats)
    assert parsed is not None and parsed.scope is None and parsed.category is None
    assert stats.unknown_vocabulary == {"rodzaj_zam_budowlanego": 1, "kategoria": 1}


def test_missing_values_stay_none_never_zero() -> None:
    assert parse_volume("") is None and parse_volume("abc") is None and parse_volume("0") is None and parse_volume(None) is None
    assert parse_volume("1 250,5".replace(" ", "")) == 1250.5 and parse_volume("12.5") == 12.5
    assert parse_date("") is None and parse_date("2026-02-30") is None and parse_date("2026-03-02 00:00:00").isoformat() == "2026-03-02"  # type: ignore[union-attr]
    assert parcel_identifier("126101_1", "0001", None) is None and parcel_identifier(None, "0001", "1") is None
    assert parcel_identifier(" 126101_1 ", "0001", " 5/2 ") == "126101_1.0001.5/2"


# --- odczyt ZIP, limity i błędy kontraktu ----------------------------------------------------------------------------------


def test_iter_rows_streams_the_zip_and_counts_malformed_rows(tmp_path: Path) -> None:
    header, rows = read_fixture("decisions_sample.csv")
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=CSV_DELIMITER, lineterminator="\n")
    writer.writerow(header)
    for row in rows[:5]:
        writer.writerow(row)
    writer.writerow(["tylko", "trzy", "pola"])
    path = tmp_path / "x.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("a.csv", "﻿" + buffer.getvalue())
    stats = ParseStats()
    spec = partition_by_key("woj-12")
    kept = list(iter_rows(path, spec, stats))
    assert len(kept) == stats.rows_kept >= 4 and stats.rejected.get("malformed_row") == 1 and stats.rows_read == 6


@pytest.mark.parametrize(
    ("builder", "code"),
    [
        (lambda p: p.write_bytes(b"to nie jest zip"), "contract_not_a_zip"),
        (lambda p: _zip_with(p, {"a.csv": b"x", "b.csv": b"y"}), "contract_zip_members"),
        (lambda p: _zip_with(p, {"a.txt": b"x"}), "contract_zip_members"),
        (lambda p: _zip_with(p, {"a.csv": b""}), "contract_empty_csv"),
        (lambda p: _zip_with(p, {"a.csv": "numer_gunb;nazwa_organu\n1;2\n".encode()}), "contract_columns"),
        (lambda p: _zip_with(p, {"a.csv": b"0" * (MAX_COMPRESSION_RATIO * 60_000)}), "contract_compression_ratio"),
    ],
)
def test_iter_rows_refuses_files_that_break_the_contract(tmp_path: Path, builder, code: str) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "bad.zip"
    builder(path)
    with pytest.raises(PermitImportError) as caught:
        list(iter_rows(path, partition_by_key("woj-12"), ParseStats()))
    assert caught.value.code == code
    assert code.startswith("contract_")  # wada danych źródła: harmonogram blokuje partycję zamiast ponawiać


def _zip_with(path: Path, members: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)


# --- import partycji: pomijanie bez zmian, sprzątanie, wymuszenie -----------------------------------------------------------


class FakeSource:
    def __init__(self, tmp_path: Path, name: str = "decisions_sample.csv", *, etag: str | None = '"e1"') -> None:
        self.tmp_path, self.name, self.etag = tmp_path, name, etag
        self.heads = self.downloads = 0
        self.last_modified = datetime(2026, 11, 4, 22, 35, tzinfo=timezone.utc)

    def head(self, spec):  # type: ignore[no-untyped-def]
        self.heads += 1
        return RemoteFile("https://wyszukiwarka.gunb.gov.pl/x", 1, self.last_modified, self.etag)

    def download(self, spec, directory):  # type: ignore[no-untyped-def]
        self.downloads += 1
        path = zip_fixture(directory, self.name, f"{spec.key}.zip")
        return LocalFile(path, "https://wyszukiwarka.gunb.gov.pl/x", "a" * 64, path.stat().st_size, self.last_modified, self.etag)


class FakeRepo:
    def __init__(self) -> None:
        self.saved: StoredPartition | None = None
        self.calls = 0

    def stored(self, key):  # type: ignore[no-untyped-def]
        return self.saved

    def replace_partition(self, spec, rows, stats, file):  # type: ignore[no-untyped-def]
        self.calls += 1
        stored = sum(1 for _ in rows)
        self.saved = StoredPartition(spec.key, file.sha256, file.last_modified, file.etag, PARSER_VERSION, stored)
        return stored


def test_import_partition_reads_downloads_cleans_up_and_skips_an_unchanged_file(tmp_path: Path) -> None:
    source, repo = FakeSource(tmp_path), FakeRepo()
    spec = partition_by_key("woj-12")
    first = import_partition(spec, source, repo, tmp_path / "work")  # type: ignore[arg-type]
    assert first.status == "imported" and first.rows_stored >= 160 and first.rows_read == 164 and first.sha256 == "a" * 64
    assert not list((tmp_path / "work").glob("*.zip"))  # surowy plik nie zostaje na dysku
    again = import_partition(spec, source, repo, tmp_path / "work")  # type: ignore[arg-type]
    assert again.status == "unchanged" and again.reason == "source_headers_match" and again.bytes_downloaded == 0
    assert again.rows_stored == first.rows_stored and source.downloads == 1 and repo.calls == 1  # drugi przebieg: HEAD, bez pobrania


def test_same_content_under_new_headers_and_a_parser_change_are_handled(tmp_path: Path) -> None:
    source, repo = FakeSource(tmp_path), FakeRepo()
    spec = partition_by_key("woj-12")
    import_partition(spec, source, repo, tmp_path / "w")  # type: ignore[arg-type]
    source.etag = '"e2"'  # GUNB regeneruje plik co noc: zmieniony nagłówek, ta sama treść → pobranie, ale bez ponownego zapisu
    same = import_partition(spec, source, repo, tmp_path / "w")  # type: ignore[arg-type]
    assert same.status == "unchanged" and same.reason == "sha256_match" and same.bytes_downloaded > 0 and repo.calls == 1
    forced = import_partition(spec, source, repo, tmp_path / "w", force=True)  # type: ignore[arg-type]
    assert forced.status == "imported" and repo.calls == 2
    assert repo.saved is not None
    repo.saved = StoredPartition(spec.key, "a" * 64, source.last_modified, source.etag, "gunb-csv-0", 1)  # starsza wersja parsera
    assert import_partition(spec, source, repo, tmp_path / "w").status == "imported"  # type: ignore[arg-type]


def test_last_modified_alone_is_enough_when_the_server_sends_no_etag(tmp_path: Path) -> None:
    source, repo = FakeSource(tmp_path, etag=None), FakeRepo()
    spec = partition_by_key("woj-12")
    import_partition(spec, source, repo, tmp_path / "w")  # type: ignore[arg-type]
    assert import_partition(spec, source, repo, tmp_path / "w").reason == "source_headers_match"  # type: ignore[arg-type]
    source.last_modified = datetime(2026, 11, 5, 22, 0, tzinfo=timezone.utc)
    assert import_partition(spec, source, repo, tmp_path / "w").reason == "sha256_match"  # type: ignore[arg-type]


def test_a_failed_parse_still_removes_the_downloaded_file(tmp_path: Path) -> None:
    source, repo = FakeSource(tmp_path), FakeRepo()

    def broken_download(spec, directory):  # type: ignore[no-untyped-def]
        path = directory / "bad.zip"
        path.write_bytes(b"nie zip")
        return LocalFile(path, "u", "b" * 64, 7, None, None)

    source.download = broken_download  # type: ignore[method-assign]
    with pytest.raises(PermitImportError):
        import_partition(partition_by_key("woj-12"), source, repo, tmp_path / "w")  # type: ignore[arg-type]
    assert not (tmp_path / "w" / "bad.zip").exists()


# --- pobranie HTTP: allowlista hosta, limity, błędy ------------------------------------------------------------------------


def _http_source(handler, **kwargs) -> HttpPermitFileSource:  # type: ignore[no-untyped-def]
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    return HttpPermitFileSource("https://wyszukiwarka.gunb.gov.pl/", client=client, **kwargs)


def test_http_source_reads_headers_streams_the_file_and_computes_sha256(tmp_path: Path) -> None:
    payload = b"PK-fake-zip-bytes" * 100

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://wyszukiwarka.gunb.gov.pl/pliki_pobranie/wynik_malopolskie.zip"
        headers = {"Last-Modified": "Wed, 04 Nov 2026 22:35:36 GMT", "ETag": '"abc"', "Content-Length": str(len(payload))}
        return httpx.Response(200, headers=headers, content=b"" if request.method == "HEAD" else payload)

    source = _http_source(handler)
    spec = partition_by_key("woj-12")
    remote = source.head(spec)
    assert remote.etag == '"abc"' and remote.last_modified == datetime(2026, 11, 4, 22, 35, 36, tzinfo=timezone.utc)
    local = source.download(spec, tmp_path)
    import hashlib

    assert local.sha256 == hashlib.sha256(payload).hexdigest() and local.size_bytes == len(payload) and local.path.read_bytes() == payload


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(404), "download_http_404"),
        (httpx.Response(503), "download_http_503"),
        (httpx.Response(302, headers={"Location": "https://inny-host.example/x.zip"}), "download_http_302"),
        (httpx.Response(200, content=b""), "download_empty"),
    ],
)
def test_http_source_maps_failures_to_codes_without_following_redirects(tmp_path: Path, response: httpx.Response, code: str) -> None:
    source = _http_source(lambda request: response)
    with pytest.raises(PermitImportError) as caught:
        source.download(partition_by_key("woj-12"), tmp_path)
    assert caught.value.code == code and not list(tmp_path.glob("*.zip"))


def test_http_source_enforces_size_limits_and_rejects_non_https(tmp_path: Path) -> None:
    big = _http_source(lambda r: httpx.Response(200, content=b"x" * 5000), max_bytes=1000)
    with pytest.raises(PermitImportError, match="limit"):
        big.download(partition_by_key("woj-12"), tmp_path)
    declared = _http_source(lambda r: httpx.Response(200, headers={"Content-Length": "999999"}, content=b"x"), max_bytes=1000)
    with pytest.raises(PermitImportError) as caught:
        declared.download(partition_by_key("woj-12"), tmp_path)
    assert caught.value.code == "download_too_large"
    with pytest.raises(ValueError):
        HttpPermitFileSource("http://wyszukiwarka.gunb.gov.pl/")

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nie ma sieci https://sekret.example/token")

    with pytest.raises(PermitImportError) as transport:
        _http_source(boom).head(partition_by_key("woj-12"))
    assert transport.value.code == "download_transport" and "sekret" not in str(transport.value)  # adres z wyjątku httpx nie wycieka


# --- baza: atomowa wymiana partycji i odczyt wyniku -------------------------------------------------------------------------


@pytest.fixture()
def clean_permits():  # type: ignore[no-untyped-def]
    def wipe() -> None:
        with SessionLocal() as session:
            session.execute(text("DELETE FROM permit_partitions"))  # kaskada usuwa rekordy
            session.commit()

    wipe()
    yield
    wipe()


def _import(tmp_path: Path, key: str, name: str, repo: SqlPermitRepository | None = None, **kwargs):  # type: ignore[no-untyped-def]
    return import_partition(partition_by_key(key), FakeSource(tmp_path, name), repo or SqlPermitRepository(SessionLocal), tmp_path / "w", **kwargs)


@pytest.mark.integration
def test_partition_is_replaced_atomically_and_duplicates_are_merged(tmp_path: Path, clean_permits) -> None:  # type: ignore[no-untyped-def]
    result = _import(tmp_path, "woj-12", "decisions_sample.csv")
    assert result.status == "imported" and result.rows_stored == result.rows_kept - result.duplicates
    with SessionLocal() as session:
        stored = session.execute(text("SELECT count(*) FROM building_permits WHERE partition_key = 'woj-12'")).scalar_one()
        meta = session.execute(
            text("SELECT rows_read, rows_kept, rows_stored, source_sha256, parser_version, data_as_of FROM permit_partitions WHERE partition_key='woj-12'")
        ).one()
    assert stored == result.rows_stored == meta[2] and meta[0] == 164 and meta[3] == "a" * 64 and meta[4] == PARSER_VERSION and meta[5] is not None
    # ponowny import (wymuszony) zastępuje rekordy, nie dokleja ich
    again = _import(tmp_path, "woj-12", "decisions_sample.csv", force=True)
    with SessionLocal() as session:
        assert session.execute(text("SELECT count(*) FROM building_permits")).scalar_one() == again.rows_stored == result.rows_stored


@pytest.mark.integration
def test_failure_in_the_middle_of_a_stream_keeps_the_previous_partition(tmp_path: Path, clean_permits) -> None:  # type: ignore[no-untyped-def]
    repo = SqlPermitRepository(SessionLocal)
    first = _import(tmp_path, "woj-12", "decisions_sample.csv", repo)
    rows, _ = parse_all("decision", "decisions_sample.csv")

    def exploding():  # type: ignore[no-untyped-def]
        yield from rows[:20]
        raise PermitImportError("contract_columns", "uszkodzony w połowie")

    local = LocalFile(tmp_path / "x.zip", "u", "c" * 64, 1, None, None)
    with pytest.raises(PermitImportError):
        repo.replace_partition(partition_by_key("woj-12"), exploding(), ParseStats(), local)
    with SessionLocal() as session:
        assert session.execute(text("SELECT count(*) FROM building_permits")).scalar_one() == first.rows_stored
        assert session.execute(text("SELECT source_sha256 FROM permit_partitions WHERE partition_key='woj-12'")).scalar_one() == "a" * 64


def _first_krakow_parcel() -> str:
    rows, _ = parse_all("decision", "decisions_sample.csv")
    return next(r.parcel_identifier for r in rows if r.parcel_identifier.startswith(KRAKOW_UNIT))


@pytest.mark.integration
def test_result_distinguishes_documents_no_documents_missing_file_and_a_broken_store(tmp_path: Path, clean_permits) -> None:  # type: ignore[no-untyped-def]
    parcel = _first_krakow_parcel()
    none_imported = build_permits_result(parcel_identifier=parcel)
    assert (none_imported.status, none_imported.reason_code) == ("no_coverage", "PERMITS_PARTITION_NOT_IMPORTED")
    assert "woj-12" in none_imported.missing_partitions and none_imported.items == []

    _import(tmp_path, "woj-12", "decisions_sample.csv")
    partial = build_permits_result(parcel_identifier=parcel)
    assert partial.status == "available" and partial.contract_status == "confirmed" and partial.reason_code is None
    item = partial.items[0]
    assert item.parcel_identifier == parcel and item.match_method == "parcel_id" and item.confidence == "high"
    assert item.document_kind == "decision" and item.status == "registered" and "nie rozróżnia" in item.status_label
    assert item.decision_number and item.document_date is not None and item.official_url is None
    assert partial.missing_partitions == ["zgl-2016-2021", "zgl-2022-up"]
    assert any("niepełny" in w for w in partial.warnings) and partial.coverage[0].partition_key == "woj-12"
    assert partial.source is not None and partial.source.data_as_of is not None and partial.source.data_as_of_status == "known"

    _import(tmp_path, "zgl-2022-up", "notifications_sample.csv")
    _import(tmp_path, "zgl-2016-2021", "notifications_sample.csv")
    full = build_permits_result(parcel_identifier=parcel)
    assert full.missing_partitions == [] and not any("niepełny" in w for w in full.warnings)

    other = build_permits_result(parcel_identifier="126101_1.9999.99999")
    assert (other.status, other.reason_code) == ("no_match", "PERMITS_NO_DOCUMENTS_FOR_PARCEL")
    assert other.items == [] and any("nie oznacza braku pozwoleń" in w for w in other.warnings)  # brak dokumentów ≠ brak pozwoleń

    warsaw = build_permits_result(parcel_identifier="146501_1.0001.1")  # województwo mazowieckie nie jest zaimportowane
    assert (warsaw.status, warsaw.reason_code) == ("no_coverage", "PERMITS_PARTITION_NOT_IMPORTED")


@pytest.mark.integration
def test_store_failure_is_unavailable_and_unexpected_errors_are_unknown() -> None:
    def broken_session():  # type: ignore[no-untyped-def]
        raise OperationalError("SELECT 1", {}, Exception("baza leży"))

    result = build_permits_result(parcel_identifier="126101_1.0001.1", session_factory=broken_session)
    assert (result.status, result.reason_code) == ("unavailable", "PERMITS_STORE_UNAVAILABLE") and result.contract_status == "confirmed"

    class Exploding:
        def fetch(self, parcel_identifier: str):  # type: ignore[no-untyped-def]
            raise RuntimeError("nieprzewidziane")

    assert analyze_permits(Exploding(), parcel_identifier="126101_1.0001.1").status == "unknown"  # type: ignore[arg-type]
    assert analyze_permits(None, parcel_identifier="126101_1.0001.1").reason_code == "PERMITS_CONTRACT_NOT_CONFIRMED"
    with pytest.raises(PermitStoreError):
        SqlPermitSource(SessionLocal).fetch("zły-identyfikator")


@pytest.mark.integration
def test_documents_are_capped_but_counted(tmp_path: Path, clean_permits) -> None:  # type: ignore[no-untyped-def]
    _import(tmp_path, "woj-12", "decisions_sample.csv")
    parcel = _first_krakow_parcel()
    with SessionLocal() as session:
        for number in range(60):
            session.execute(
                text(
                    "INSERT INTO building_permits (partition_key, permit_id, authority, document_kind, status, decision_date, parcel_identifier) "
                    "VALUES ('woj-12', :pid, 'Starosta', 'decision', 'registered', DATE '2026-01-01', :parcel)"
                ),
                {"pid": f"SYN/{number}", "parcel": parcel},
            )
        session.commit()
    result = build_permits_result(parcel_identifier=parcel)
    assert result.documents_total >= 61 and len(result.items) == 50 and result.status == "available"


# --- harmonogram (BK-806): runner partycji i zakładanie partycji ------------------------------------------------------------


class _Control:
    def __init__(self) -> None:
        self.saved: list[dict] = []

    def checkpoint(self, data: dict) -> None:
        self.saved.append(data)


def test_scheduler_runner_reports_rows_bytes_and_blocks_on_contract_defects(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.imports.application.gunb_import import PermitImportResult
    from app.modules.imports.application.scheduler import PartitionFailure
    from app.modules.imports.domain.scheduler import PartitionKey, is_data_defect
    from app.modules.imports.infrastructure import scheduler_runners

    runner = scheduler_runners.GunbPartitionRunner()
    key = PartitionKey("gunb_rwdz", "woj-12")
    assert runner.host == "wyszukiwarka.gunb.gov.pl" and runner.estimated_bytes(key) > 0
    outcomes = iter(
        [
            PermitImportResult("woj-12", "imported", rows_stored=525200, bytes_downloaded=35_824_918, sha256="d" * 64),
            PermitImportResult("woj-12", "unchanged", "source_headers_match", rows_stored=525200, sha256="d" * 64),
            PermitImportResult("woj-12", "failed", "contract_columns"),
            PermitImportResult("woj-12", "failed", "download_http_503"),
        ]
    )
    monkeypatch.setattr(scheduler_runners, "run_permits_command", lambda keys, **kw: [next(outcomes)])
    control = _Control()
    done = runner.run(key, control)  # type: ignore[arg-type]
    assert (done.content_sha256, done.item_count, done.bytes_downloaded) == ("d" * 64, 525200, 35_824_918)
    unchanged = runner.run(key, control)  # type: ignore[arg-type]
    assert unchanged.content_sha256 == done.content_sha256 and unchanged.bytes_downloaded == 0  # ten sam digest = bez nowego wydania
    with pytest.raises(PartitionFailure) as contract:
        runner.run(key, control)  # type: ignore[arg-type]
    assert contract.value.code == "contract_columns" and is_data_defect(contract.value.code)  # zmieniony plik blokuje partycję
    with pytest.raises(PartitionFailure) as transport:
        runner.run(key, control)  # type: ignore[arg-type]
    assert transport.value.code == "download_http_503" and not is_data_defect(transport.value.code)  # awaria sieci: backoff i ponowienie
    assert control.saved[0]["rows_stored"] == 525200


@pytest.mark.integration
def test_seed_creates_the_eighteen_partitions_once() -> None:
    from app.modules.imports.api.scheduler_cli import seed_partitions
    from app.modules.imports.composition import PostgresSchedulerRepository

    with SessionLocal() as session:
        repo = PostgresSchedulerRepository(session)
        try:
            first = seed_partitions(repo, "gunb_rwdz")
            second = seed_partitions(repo, "gunb_rwdz")
            keys = sorted(p.key.teryt for p in repo.partitions("gunb_rwdz"))
        finally:
            session.execute(text("DELETE FROM import_partitions WHERE source = 'gunb_rwdz'"))
            session.commit()
    assert first == {"source": "gunb_rwdz", "files": 18, "created": 18} and second["created"] == 0
    assert keys == sorted(spec.key for spec in all_partitions())
