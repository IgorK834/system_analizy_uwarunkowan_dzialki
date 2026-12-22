import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.logging import configure_logging
from app.core.metrics_http import MetricsMiddleware
from app.core.request_id import RequestIdMiddleware
from app.core.response_headers import SensitiveResponseHeadersMiddleware
from app.core.settings import settings
from app.core.startup_checks import check_startup
from app.core.timing import TimingMiddleware, install_httpx_counter
from app.modules.location.api.router import router as address_search_router
from app.modules.location.api.units_router import router as units_search_router
from app.modules.documents.api.router import router as documents_router
from app.routers.analyze import router as analyze_router
from app.routers.analyze_jobs import router as analyze_jobs_router
from app.routers.coverage import router as coverage_router
from app.routers.exports import router as exports_router
from app.routers.error_handlers import EXPOSED_RESPONSE_HEADERS, register_error_handlers
from app.routers.geocode import router as geocode_router
from app.routers.health import router as health_router
from app.routers.map_tiles import router as map_tiles_router
from app.routers.metrics import router as metrics_router
from app.routers.mpzp_review import router as mpzp_review_router
from app.routers.operations import router as operations_router
from app.routers.pog_coverage import router as pog_coverage_router
from app.routers.raster_admin import router as raster_admin_router
from app.routers.report import router as report_router
from app.routers.terrain_tiles import router as terrain_tiles_router
from app.routers.v1_admin_keys import router as v1_admin_keys_router
from app.routers.v1_analyses import router as v1_analyses_router
from app.routers.watches import router as watches_router
from app.services.basemap_tiles import close_basemap_proxy
from app.services.wms_tiles import wms_tile_registry

configure_logging()
# #339: odmowa startu przy wielu procesach lub profilu production bez stałego klucza tokenów oraz przy puli ponad budżet.
check_startup()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # #338: pętla workera analiz w procesie API (E2E, rozwój bez osobnego kontenera); produkcja uruchamia osobny proces.
    embedded: tuple[asyncio.Event, asyncio.Task[None]] | None = None
    if settings.analysis_embedded_worker:
        from app.modules.analysis.worker_runtime import build_worker

        stop = asyncio.Event()
        embedded = (stop, asyncio.create_task(build_worker().run(stop)))
    yield
    if embedded is not None:
        embedded[0].set()
        await asyncio.gather(embedded[1], return_exceptions=True)
    await wms_tile_registry.aclose()
    await close_basemap_proxy()


app = FastAPI(
    title=settings.app_title,
    version=settings.app_version,
    lifespan=lifespan,
    # #340: w profilu production dokumentacja API jest wyłączona (404).
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.backend_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "Age",
        "ETag",
        "X-Tile-Cache",
        "X-Pog-Release",
        "X-Pog-Edition",
        "X-Pog-Tile-Schema",
        "X-Pog-Tile-Features",
        # BK-505: front pokazuje hash paczki podawany poza archiwum.
        "X-Audit-Package-SHA256",
        "X-Audit-Exporter-Version",
        # #332: skrót snapshotu odczytanego permalinku.
        "X-Snapshot-SHA256",
        # AU-210: front sprawdza sumę pliku z obrysem i bierze jego nazwę z nagłówka.
        "X-Export-SHA256",
        "Content-Disposition",
        # AU-003: front odczytuje identyfikator zgłoszenia i czas oczekiwania po 429.
        *EXPOSED_RESPONSE_HEADERS,
    ],
)
# AU-012: ``Referrer-Policy: no-referrer`` i ``Cache-Control: private, no-store`` dla raportów i tokenów
# (dodany po CORS, więc obejmuje też odpowiedzi błędów tych ścieżek).
app.add_middleware(SensitiveResponseHeadersMiddleware)
# Dodany po CORS, więc najbardziej zewnętrzny z middleware aplikacji: ``X-Request-ID`` trafia też do
# odpowiedzi na preflight i do odpowiedzi błędów. Handler ``Exception`` (poza middleware) odczytuje
# identyfikator ze ``scope["state"]``.
app.add_middleware(RequestIdMiddleware)

# #341: metryki Prometheus (żądania HTTP per trasa i wychodzące per źródło); ``GET /metrics`` jest za tokenem.
install_httpx_counter()
app.add_middleware(MetricsMiddleware)

# Task 27.2 (BK-605): opcjonalny pomiar etapów i żądań wychodzących; dodany jako ostatni, więc najbardziej zewnętrzny.
if settings.request_timing_enabled:
    app.add_middleware(TimingMiddleware)

register_error_handlers(app)


app.include_router(analyze_jobs_router)
app.include_router(v1_analyses_router)
app.include_router(v1_admin_keys_router)
app.include_router(watches_router)
app.include_router(analyze_router)
app.include_router(exports_router)
app.include_router(coverage_router)
app.include_router(pog_coverage_router)
app.include_router(health_router)
app.include_router(metrics_router)
app.include_router(geocode_router)
app.include_router(map_tiles_router)
app.include_router(terrain_tiles_router)
app.include_router(operations_router)
app.include_router(mpzp_review_router)
app.include_router(raster_admin_router)
app.include_router(report_router)
app.include_router(address_search_router)
app.include_router(units_search_router)
app.include_router(documents_router)
