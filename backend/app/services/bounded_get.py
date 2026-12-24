"""GET z limitem rozmiaru egzekwowanym w trakcie pobierania, liczonym po dekompresji (GDOŚ, KIUT)."""

from __future__ import annotations

import httpx


async def get_bounded(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, str],
    timeout: float,
    max_bytes: int,
) -> tuple[httpx.Response, bool]:
    """Zwraca ``(odpowiedź, za_duża)``; po przekroczeniu limitu pobieranie się kończy, a treść jest pusta."""
    async with client.stream("GET", url, params=params, timeout=timeout) as streamed:
        declared = streamed.headers.get("content-length")
        too_large = bool(declared and declared.isdigit() and int(declared) > max_bytes)
        body = bytearray()
        if not too_large:
            async for chunk in streamed.aiter_bytes():
                body += chunk
                if len(body) > max_bytes:
                    too_large = True
                    body.clear()
                    break
        # Treść jest już zdekodowana, więc nagłówki kompresji i długości nie mogą przejść dalej.
        headers = {key: streamed.headers[key] for key in ("content-type", "last-modified") if key in streamed.headers}
        response = httpx.Response(streamed.status_code, headers=headers, content=bytes(body), request=streamed.request)
    return response, too_large
