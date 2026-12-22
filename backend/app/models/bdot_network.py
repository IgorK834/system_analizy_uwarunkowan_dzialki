"""Wersjonowane ścieżki piesze (``OT_SKRP_L``), przystanki (``OT_OIKM_P``) i cmentarze (``OT_KUSC_A``, #322, migracja 060) BDOT10k w EPSG:2180 (BK-803, migracja 046).

Jedna tabela dla klas o różnej geometrii (linia / punkt / poligon): ``class_code`` je rozróżnia. Nazwy przystanków (tekst wolny) nie są
przechowywane — tylko rodzaj, położenie i kategoria istnienia (minimalizacja zakresu, jak w pozostałych tabelach BDOT10k).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.types import ClippedString


class BdotNetworkFeature(Base):
    __tablename__ = "bdot_network_features"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    data_release_id: Mapped[int] = mapped_column(ForeignKey("data_releases.id"), nullable=False)
    class_code: Mapped[str] = mapped_column(String(16), nullable=False)
    local_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(ClippedString(80), nullable=False)
    position: Mapped[str | None] = mapped_column(ClippedString(80))
    existence_category: Mapped[str | None] = mapped_column(ClippedString(40))
    feature_version_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    geometry: Mapped[Any] = mapped_column(Geometry("GEOMETRY", srid=2180, spatial_index=False), nullable=False)
    __table_args__ = (
        UniqueConstraint("data_release_id", "class_code", "local_id", name="uq_bdot_network_release_class_local_id"),
        CheckConstraint(
            "class_code IN ('OT_SKRP_L', 'OT_OIKM_P', 'OT_KUSC_A', 'OT_KUPG_A', 'OT_KUPG_P')", name="ck_bdot_network_class"
        ),
        CheckConstraint("NOT ST_IsEmpty(geometry) AND ST_IsValid(geometry)", name="ck_bdot_network_geometry"),
        Index("ix_bdot_network_geometry_gist", "geometry", postgresql_using="gist"),
        Index("ix_bdot_network_release_class", "data_release_id", "class_code"),
    )
