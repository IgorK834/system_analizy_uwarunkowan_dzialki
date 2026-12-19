"""``GET /metrics`` — eksport Prometheus za uwierzytelnieniem (#341, Task 25.4).

Endpoint nigdy nie jest publiczny: wymaga ``Authorization: Bearer <METRICS_TOKEN>`` (porównanie w stałym czasie), a bez
skonfigurowanego tokenu odpowiada 404 (fail closed — nie ujawnia, że eksport istnieje). Limit zapytań działa przed sprawdzeniem
tokenu, więc ogranicza też zgadywanie. Metryki nie zawierają identyfikatorów działek, adresów ani danych użytkowników.
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Response

from app.core import metrics
from app.core.rate_limit import rate_limit
from app.core.settings import settings

_metrics_limit = rate_limit(settings.rate_limit_data_per_minute)

router = APIRouter(prefix="", tags=["metrics"], dependencies=[Depends(_metrics_limit)])

_BEARER = "bearer "


def require_metrics_token(authorization: str | None = Header(default=None, include_in_schema=False)) -> None:
    configured = settings.metrics_token
    if configured is None:
        raise HTTPException(status_code=404, detail="Not Found")
    supplied = ""
    if authorization is not None and authorization.lower().startswith(_BEARER):
        supplied = authorization[len(_BEARER):].strip()
    if not secrets.compare_digest(supplied.encode("utf-8"), configured.get_secret_value().strip().encode("utf-8")):
        raise HTTPException(status_code=401, detail="Unauthorized", headers={"WWW-Authenticate": "Bearer"})


@router.get(
    "/metrics",
    summary="Metryki Prometheus (wymaga tokenu)",
    description=(
        "Eksport w formacie tekstowym Prometheus: żądania HTTP per trasa, czasy analiz i etapów, żądania do źródeł "
        "per źródło i wynik, wyniki sekcji, przekroczenia budżetu RU i degradacje limitera. Wymaga "
        "`Authorization: Bearer <METRICS_TOKEN>`; bez skonfigurowanego tokenu endpoint jest wyłączony (404)."
    ),
    dependencies=[Depends(require_metrics_token)],
    response_class=Response,
    responses={200: {"content": {"text/plain": {}}}, 401: {"description": "Brak lub zły token."}, 404: {"description": "Eksport wyłączony."}},
)
def get_metrics() -> Response:
    return Response(content=metrics.render_metrics(), media_type=metrics.METRICS_CONTENT_TYPE, headers={"Cache-Control": "no-store"})
