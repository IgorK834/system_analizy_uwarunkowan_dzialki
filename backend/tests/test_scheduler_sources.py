"""BK-806/803/804: źródła harmonogramu — okresy odświeżania per źródło, runner BDOT10k, lista powiatów z katalogu paczek i usługi compose."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml
from sqlalchemy import text

from app.core.settings import settings
from app.db.session import SessionLocal
from app.modules.imports.api import scheduler_cli
from app.modules.imports.api.scheduler_cli import refresh_hours_for, seed_partitions
from app.modules.imports.application.scheduler import PartitionFailure
from app.modules.imports.composition import (
    Bdot10kDownloadError,
    Bdot10kReadError,
    Bdot10kValidationError,
    PostgresSchedulerRepository,
    list_bdot_powiat_codes,
)
from app.modules.imports.domain.scheduler import PartitionKey, is_data_defect
from app.modules.imports.infrastructure import scheduler_runners

REPO = Path(os.environ.get("REPO_ROOT") or Path(__file__).resolve().parents[2])


def test_refresh_period_depends_on_the_source() -> None:
    assert refresh_hours_for("gunb_rwdz") == settings.import_refresh_hours_gunb == 24  # codziennie: przebieg bez zmian to tylko HEAD
    assert refresh_hours_for("bdot10k") == settings.import_refresh_hours_bdot == 720  # miesięcznie: każdy przebieg pobiera paczkę
    assert refresh_hours_for("pog_app") == refresh_hours_for(None) == settings.import_scheduler_refresh_hours


@dataclass
class _Source:
    content_hash: str | None = None


@dataclass
class _Http:
    content: bytes
    source: _Source


class _Ogc:
    def __init__(self, body: str) -> None:
        self.body = body
        self.requested: list[dict] = []

    def fetch_resource(self, url: str, *, params: dict | None = None, operation: str = "HTTP", **_: object) -> _Http:
        self.requested.append({"url": url, **(params or {})})
        return _Http(self.body.encode(), _Source())


def _catalog_xml(codes: list[str]) -> str:
    members = "".join(f"<wfs:member><ms:BDOT10k_powiaty><ms:TERYT>{code}</ms:TERYT></ms:BDOT10k_powiaty></wfs:member>" for code in codes)
    return f'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ms="http://mapserver.gis.umn.edu/mapserver">{members}</wfs:FeatureCollection>'


def test_powiat_codes_come_from_the_catalog_service_without_geometry() -> None:
    codes = [f"{n:04d}" for n in range(101, 481)]  # 380 kodów
    ogc = _Ogc(_catalog_xml(codes + codes[:5]))  # powtórzenia są scalane
    result = list_bdot_powiat_codes(ogc)  # type: ignore[arg-type]
    assert result == sorted(set(codes)) and len(result) == 380
    request = ogc.requested[0]
    assert request["url"].endswith("/PobieranieBDOT10k") and request["typeNames"] == "ms:BDOT10k_powiaty" and request["PROPERTYNAME"] == "TERYT"


def test_a_partial_catalog_answer_is_an_error_not_a_guess() -> None:
    with pytest.raises(Bdot10kValidationError, match="tylko 3"):
        list_bdot_powiat_codes(_Ogc(_catalog_xml(["1261", "0262", "1465"])))  # type: ignore[arg-type]
    with pytest.raises(Bdot10kValidationError):
        list_bdot_powiat_codes(_Ogc("<html>awaria</html>"))  # type: ignore[arg-type]


class _Control:
    def __init__(self) -> None:
        self.saved: list[dict] = []

    def checkpoint(self, data: dict) -> None:
        self.saved.append(data)


@dataclass
class _Outcome:
    status: str
    stats: dict


def test_bdot_runner_reports_digest_items_bytes_and_maps_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = scheduler_runners.BdotPartitionRunner()
    key = PartitionKey("bdot10k", "1261")
    assert runner.host == "opendata.geoportal.gov.pl" and runner.estimated_bytes(key) >= 89 * 1024 * 1024
    answers = iter(
        [
            _Outcome("succeeded", {"package_sha256": "e" * 64, "roads_imported": 33585, "buildings_imported": 90563, "package_bytes": 35_198_806, "created": 1}),
            Bdot10kValidationError("paczka dotyczy innego powiatu"),
            Bdot10kReadError("uszkodzony GML"),
            Bdot10kDownloadError("HTTP 503"),
        ]
    )

    def fake(session, **kwargs):  # type: ignore[no-untyped-def]
        assert kwargs["source_id"] == "bdot10k" and kwargs["powiat"] == "1261" and kwargs["dry_run"] is False
        item = next(answers)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(scheduler_runners, "run_bdot10k_command", fake)
    control = _Control()
    done = runner.run(key, control)  # type: ignore[arg-type]
    assert (done.content_sha256, done.item_count, done.bytes_downloaded) == ("e" * 64, 33585 + 90563, 35_198_806) and control.saved[0]["created"] == 1
    for expected, defect in (("qa_bdot10k_package", True), ("gml_bdot10k_read", True), ("download_error", False)):
        with pytest.raises(PartitionFailure) as caught:
            runner.run(key, control)  # type: ignore[arg-type]
        assert caught.value.code == expected and is_data_defect(expected) is defect  # wada paczki blokuje partycję, awaria sieci ponawia z backoffem


@pytest.mark.integration
def test_seed_for_bdot10k_creates_one_partition_per_powiat_once(monkeypatch: pytest.MonkeyPatch) -> None:
    codes = [f"{n:04d}" for n in range(101, 481)]
    monkeypatch.setattr(scheduler_cli, "list_bdot_powiat_codes", lambda: codes)
    with SessionLocal() as session:
        repo = PostgresSchedulerRepository(session)
        try:
            first = seed_partitions(repo, "bdot10k")
            second = seed_partitions(repo, "bdot10k")
            stored = session.execute(text("SELECT count(*) FROM import_partitions WHERE source = 'bdot10k'")).scalar_one()
        finally:
            session.execute(text("DELETE FROM import_partitions WHERE source = 'bdot10k'"))
            session.commit()
    assert first == {"source": "bdot10k", "powiats": 380, "created": 380} and second["created"] == 0 and stored == 380


def test_compose_has_one_scheduler_per_source_sharing_the_base_service() -> None:
    compose = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    commands = {name: services[name]["command"][-1] for name in ("import-scheduler", "import-scheduler-gunb", "import-scheduler-bdot")}
    assert commands == {"import-scheduler": "pog_app", "import-scheduler-gunb": "gunb_rwdz", "import-scheduler-bdot": "bdot10k"}
    for name in ("import-scheduler-gunb", "import-scheduler-bdot"):
        assert services[name]["extends"]["service"] == "import-scheduler"
    env = services["import-scheduler"]["environment"]
    assert "IMPORT_REFRESH_HOURS_GUNB" in env and "IMPORT_REFRESH_HOURS_BDOT" in env
