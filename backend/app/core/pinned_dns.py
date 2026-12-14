"""Transport httpx z przypiętym, sprawdzonym adresem IP — obrona przed DNS rebinding (D-12, #382).

Problem: strażnik SSRF, który najpierw rozwiązuje nazwę i sprawdza adresy, a potem pozwala bibliotece HTTP
rozwiązać nazwę *ponownie* przy łączeniu, jest podatny na TOCTOU. Serwer DNS atakującego (TTL 0) odpowiada
za pierwszym razem adresem publicznym, a za drugim ``127.0.0.1``/``169.254.169.254``.

Rozwiązanie: sprawdzenie i połączenie dzieją się w jednym miejscu — w backendzie sieciowym ``httpcore``.
``connect_tcp(host, port)`` rozwiązuje nazwę **raz**, sprawdza **wszystkie** zwrócone adresy
(``ipaddress.is_global``; jeden niedozwolony adres odrzuca całą odpowiedź) i łączy się z konkretnym,
sprawdzonym IP. Warstwę wyżej ``httpcore`` zostawia bez zmian nazwę hosta, więc:

* nagłówek ``Host`` pozostaje oryginalny,
* SNI i weryfikacja certyfikatu TLS dotyczą nazwy, a nie adresu IP,
* przekierowania i allowlisty (rozstrzygane wyżej, po nazwie) działają jak dotąd.

Przy wielu adresach próbujemy kolejnych tylko spośród już sprawdzonych. Liczniki w ``PinningStats`` pozwalają
testom i metrykom sprawdzić, że niedozwolone połączenia nie powstały (``blocked`` rośnie, ``connected`` nie).

Uwaga operacyjna: gdy środowisko ma proxy (``HTTPS_PROXY``/``trust_env``), nazwę rozwiązuje proxy i to ono
łączy się z celem; przypięcie nie ma wtedy zastosowania. Wdrożenie produkcyjne nie używa proxy wychodzącego.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import ssl
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import httpcore
import httpx

Resolver = Callable[[str, int], Sequence[str]]
"""Rozwiązuje (host, port) do listy adresów IP w postaci tekstowej."""


class BlockedAddressError(httpcore.ConnectError):
    """Nazwa wskazuje na adres niepubliczny albo nie da się jej rozwiązać; połączenie nie zostało nawiązane."""


@dataclass
class PinningStats:
    """Liczniki dla testów i metryk: ``blocked`` — odrzucone rozwiązania, ``connected`` — nawiązane połączenia."""

    resolved: int = 0
    blocked: int = 0
    connected: int = 0


def system_resolver(host: str, port: int) -> list[str]:
    """Domyślny resolver: ``getaddrinfo`` z unikalnymi adresami w kolejności odpowiedzi systemu."""
    seen: dict[str, None] = {}
    for _family, _type, _proto, _canon, sockaddr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        seen.setdefault(str(sockaddr[0]), None)
    return list(seen)


def is_public_address(address: str) -> bool:
    """Czy adres IP jest publiczny (``is_global``); odrzuca m.in. CGNAT 100.64.0.0/10 i adresy mapowane IPv4."""
    try:
        parsed = ipaddress.ip_address(address.split("%", maxsplit=1)[0])
    except ValueError:
        return False
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        parsed = parsed.ipv4_mapped
    return parsed.is_global and not (
        parsed.is_multicast or parsed.is_private or parsed.is_loopback or parsed.is_link_local
        or parsed.is_reserved or parsed.is_unspecified
    )


def check_addresses(
    host: str, addresses: Iterable[str], *, allow: Callable[[str], bool] = is_public_address
) -> list[str]:
    """Zwraca adresy do połączenia albo podnosi ``BlockedAddressError``, gdy którykolwiek jest niedozwolony."""
    checked = list(dict.fromkeys(addresses))
    if not checked:
        raise BlockedAddressError(f"Nazwa hosta {host!r} nie wskazuje na żaden adres IP.")
    for address in checked:
        if not allow(address):
            raise BlockedAddressError(
                f"Host {host!r} wskazuje na adres niepubliczny ({address}) — połączenie zablokowane."
            )
    return checked


def _literal_ip(host: str) -> str | None:
    try:
        return str(ipaddress.ip_address(host.strip("[]")))
    except ValueError:
        return None


class _Pinner:
    """Wspólna logika: rozwiąż raz, sprawdź wszystko, zwróć adresy do próby."""

    def __init__(
        self,
        resolver: Resolver,
        stats: PinningStats,
        allow: Callable[[str], bool],
    ) -> None:
        self._resolver = resolver
        self.stats = stats
        self._allow = allow

    def resolve(self, host: str, port: int) -> list[str]:
        literal = _literal_ip(host)
        try:
            addresses = [literal] if literal is not None else list(self._resolver(host, port))
        except OSError as exc:
            self.stats.blocked += 1
            raise BlockedAddressError(f"Nie udało się rozwiązać nazwy hosta {host!r}: {exc}") from exc
        self.stats.resolved += 1
        try:
            return check_addresses(host, addresses, allow=self._allow)
        except BlockedAddressError:
            self.stats.blocked += 1
            raise


class PinnedSyncBackend(httpcore.NetworkBackend):
    """Backend sieciowy ``httpcore`` (synchroniczny) łączący wyłącznie ze sprawdzonym adresem IP."""

    def __init__(
        self,
        resolver: Resolver = system_resolver,
        *,
        stats: PinningStats | None = None,
        allow: Callable[[str], bool] = is_public_address,
        inner: httpcore.NetworkBackend | None = None,
    ) -> None:
        self.stats = stats or PinningStats()
        self._pinner = _Pinner(resolver, self.stats, allow)
        self._inner = inner or httpcore.SyncBackend()

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.NetworkStream:
        last: Exception | None = None
        for address in self._pinner.resolve(host, port):
            try:
                stream = self._inner.connect_tcp(
                    address, port, timeout=timeout, local_address=local_address, socket_options=socket_options
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last = exc
                continue
            self.stats.connected += 1
            return stream
        assert last is not None
        raise last


class PinnedAsyncBackend(httpcore.AsyncNetworkBackend):
    """Backend sieciowy ``httpcore`` (asynchroniczny) łączący wyłącznie ze sprawdzonym adresem IP."""

    def __init__(
        self,
        resolver: Resolver = system_resolver,
        *,
        stats: PinningStats | None = None,
        allow: Callable[[str], bool] = is_public_address,
        inner: httpcore.AsyncNetworkBackend | None = None,
    ) -> None:
        self.stats = stats or PinningStats()
        self._pinner = _Pinner(resolver, self.stats, allow)
        self._inner = inner or httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        # Rozwiązanie DNS jest blokujące, więc poza pętlą zdarzeń.
        addresses = await asyncio.get_running_loop().run_in_executor(None, self._pinner.resolve, host, port)
        last: Exception | None = None
        for address in addresses:
            try:
                stream = await self._inner.connect_tcp(
                    address, port, timeout=timeout, local_address=local_address, socket_options=socket_options
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last = exc
                continue
            self.stats.connected += 1
            return stream
        assert last is not None
        raise last

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


def pinned_transport(
    backend: PinnedSyncBackend,
    *,
    verify: ssl.SSLContext | str | bool = True,
    retries: int = 0,
) -> httpx.HTTPTransport:
    """``httpx.HTTPTransport``, którego pula połączeń używa ``backend`` (weryfikacja TLS po nazwie hosta).

    Pulę podmieniamy po konstrukcji, bo ``httpx`` nie udostępnia parametru ``network_backend``; zachowanie
    pilnuje test z prawdziwym serwerem TLS (``tests/test_dns_pinning.py``), który wykryje zmianę wnętrza httpx.
    """
    transport = httpx.HTTPTransport(verify=verify, retries=retries)
    transport._pool = httpcore.ConnectionPool(  # noqa: SLF001
        ssl_context=httpx.create_ssl_context(verify=verify),
        max_connections=httpx.Limits().max_connections,
        max_keepalive_connections=httpx.Limits().max_keepalive_connections,
        keepalive_expiry=httpx.Limits().keepalive_expiry,
        retries=retries,
        network_backend=backend,
    )
    return transport


def pinned_async_transport(
    backend: PinnedAsyncBackend,
    *,
    verify: ssl.SSLContext | str | bool = True,
    retries: int = 0,
) -> httpx.AsyncHTTPTransport:
    """``httpx.AsyncHTTPTransport`` z pulą używającą ``backend`` (patrz ``pinned_transport``)."""
    transport = httpx.AsyncHTTPTransport(verify=verify, retries=retries)
    transport._pool = httpcore.AsyncConnectionPool(  # noqa: SLF001
        ssl_context=httpx.create_ssl_context(verify=verify),
        max_connections=httpx.Limits().max_connections,
        max_keepalive_connections=httpx.Limits().max_keepalive_connections,
        keepalive_expiry=httpx.Limits().keepalive_expiry,
        retries=retries,
        network_backend=backend,
    )
    return transport
