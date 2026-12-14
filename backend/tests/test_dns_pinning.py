"""DNS rebinding: nazwa rozwiązywana raz, wszystkie adresy sprawdzone, połączenie ze sprawdzonym IP (D-12, #382).

Atak: resolver zwraca adres publiczny przy kontroli, a prywatny (``127.0.0.1``, ``169.254.169.254``) przy
połączeniu. Testy podmieniają resolver tak, by tak właśnie odpowiadał, i sprawdzają licznik niedozwolonych połączeń:
``inner.connects`` (próby połączenia z siecią) musi pozostać puste. Test z prawdziwym serwerem TLS dowodzi, że
połączenie idzie do przypiętego IP, a SNI, nagłówek ``Host`` i weryfikacja certyfikatu dotyczą nazwy.
"""

from __future__ import annotations

import asyncio
import shutil
import socket
import ssl
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpcore
import httpx
import pytest

from app.modules.imports.infrastructure.ogc_client import OgcClient, OgcClientConfig, OgcTransportError
from app.services import mpzp_fetch
from app.services.mpzp_fetch import MpzpDocumentSecurityError, fetch_mpzp_document
from app.core.pinned_dns import (
    BlockedAddressError,
    PinnedAsyncBackend,
    PinnedSyncBackend,
    check_addresses,
    is_public_address,
    pinned_async_transport,
    pinned_transport,
)

PUBLIC = "93.184.216.34"


class _RecordingSyncBackend(httpcore.NetworkBackend):
    """Zamiast sieci zapisuje adres, z którym próbowano się połączyć, i odmawia połączenia."""

    def __init__(self) -> None:
        self.connects: list[str] = []

    def connect_tcp(self, host: str, port: int, timeout: Any = None, local_address: Any = None, socket_options: Any = None) -> Any:
        self.connects.append(host)
        raise httpcore.ConnectError("test: brak sieci")


class _RecordingAsyncBackend(httpcore.AsyncNetworkBackend):
    def __init__(self) -> None:
        self.connects: list[str] = []

    async def connect_tcp(self, host: str, port: int, timeout: Any = None, local_address: Any = None, socket_options: Any = None) -> Any:
        self.connects.append(host)
        raise httpcore.ConnectError("test: brak sieci")

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


def _flip_resolver(first: list[str], later: list[str]) -> Any:
    """Resolver rebinding: pierwsza odpowiedź ``first``, każda kolejna ``later``."""
    calls: list[str] = []

    def resolve(host: str, _port: int) -> list[str]:
        calls.append(host)
        return first if len(calls) == 1 else later

    resolve.calls = calls  # type: ignore[attr-defined]
    return resolve


# --- polityka adresów ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.0.0.5", "172.16.1.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0",
     "224.0.0.1", "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "nie-ip"],
)
def test_non_public_and_malformed_addresses_are_not_public(address: str) -> None:
    assert is_public_address(address) is False


def test_public_addresses_pass_and_one_private_address_rejects_the_whole_answer() -> None:
    assert check_addresses("a.example", [PUBLIC, "2606:2800:220:1:248:1893:25c8:1946"]) == [
        PUBLIC,
        "2606:2800:220:1:248:1893:25c8:1946",
    ]
    with pytest.raises(BlockedAddressError):
        check_addresses("a.example", [PUBLIC, "127.0.0.1"])  # mieszana odpowiedź: odrzucona w całości
    with pytest.raises(BlockedAddressError):
        check_addresses("a.example", [])


# --- rebinding: synchroniczny backend (OGC) --------------------------------------------------------------


def test_sync_rebinding_second_resolution_is_never_used_and_private_answer_never_connects() -> None:
    inner = _RecordingSyncBackend()
    resolver = _flip_resolver([PUBLIC], ["127.0.0.1"])
    backend = PinnedSyncBackend(resolver, inner=inner)

    with httpx.Client(transport=pinned_transport(backend)) as client:
        with pytest.raises(httpx.ConnectError):
            client.get("https://plan.example.test/wfs")

    # Rozwiązano raz, połączono z adresem, który przeszedł kontrolę; „drugiej” (prywatnej) odpowiedzi nikt nie użył.
    assert resolver.calls == ["plan.example.test"]
    assert inner.connects == [PUBLIC]
    assert backend.stats.blocked == 0


def test_sync_resolution_to_private_address_at_connect_time_blocks_connection_counter_is_zero() -> None:
    inner = _RecordingSyncBackend()
    backend = PinnedSyncBackend(lambda _h, _p: ["169.254.169.254"], inner=inner)

    with httpx.Client(transport=pinned_transport(backend)) as client:
        with pytest.raises(httpx.ConnectError) as caught:
            client.get("https://plan.example.test/latest/meta-data")

    assert isinstance(caught.value.__cause__, BlockedAddressError)
    assert inner.connects == []
    assert backend.stats.blocked == 1 and backend.stats.connected == 0


def test_sync_literal_private_ip_url_is_blocked_without_resolution() -> None:
    inner = _RecordingSyncBackend()
    resolver = _flip_resolver([PUBLIC], [PUBLIC])
    backend = PinnedSyncBackend(resolver, inner=inner)

    with httpx.Client(transport=pinned_transport(backend)) as client:
        for url in ("https://127.0.0.1/", "https://[::1]/", "https://10.1.2.3/"):
            with pytest.raises(httpx.ConnectError):
                client.get(url)

    assert inner.connects == [] and resolver.calls == [] and backend.stats.blocked == 3


def test_sync_mixed_answer_with_one_private_address_is_rejected() -> None:
    inner = _RecordingSyncBackend()
    backend = PinnedSyncBackend(lambda _h, _p: [PUBLIC, "10.0.0.1"], inner=inner)
    with httpx.Client(transport=pinned_transport(backend)) as client, pytest.raises(httpx.ConnectError):
        client.get("https://plan.example.test/")
    assert inner.connects == []


def test_sync_tries_next_checked_address_when_first_is_unreachable() -> None:
    inner = _RecordingSyncBackend()
    backend = PinnedSyncBackend(lambda _h, _p: [PUBLIC, "93.184.216.35"], inner=inner)
    with httpx.Client(transport=pinned_transport(backend)) as client, pytest.raises(httpx.ConnectError):
        client.get("https://plan.example.test/")
    assert inner.connects == [PUBLIC, "93.184.216.35"]


# --- rebinding: asynchroniczny backend (dokumenty MPZP/POG) ---------------------------------------------


async def test_async_resolution_to_private_address_never_connects() -> None:
    inner = _RecordingAsyncBackend()
    backend = PinnedAsyncBackend(lambda _h, _p: ["127.0.0.1"], inner=inner)
    async with httpx.AsyncClient(transport=pinned_async_transport(backend)) as client:
        with pytest.raises(httpx.ConnectError) as caught:
            await client.get("https://bip.example.test/uchwala.pdf")
    assert isinstance(caught.value.__cause__, BlockedAddressError)
    assert inner.connects == [] and backend.stats.blocked == 1


async def test_async_connects_only_to_the_checked_address() -> None:
    inner = _RecordingAsyncBackend()
    backend = PinnedAsyncBackend(lambda _h, _p: [PUBLIC], inner=inner)
    async with httpx.AsyncClient(transport=pinned_async_transport(backend)) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get("https://bip.example.test/uchwala.pdf")
    assert inner.connects == [PUBLIC]


async def test_mpzp_document_fetch_is_blocked_when_dns_rebinds_between_check_and_connect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pełna ścieżka: kontrola nazwy (getaddrinfo #1) przechodzi, połączenie (getaddrinfo #2) widzi 127.0.0.1."""
    answers = iter([PUBLIC, "127.0.0.1", "127.0.0.1", "127.0.0.1"])
    calls: list[str] = []

    def getaddrinfo(host: str, port: Any, *_a: Any, **_k: Any) -> list[tuple[Any, ...]]:
        calls.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (next(answers), 0))]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    connects: list[str] = []
    original = httpcore.AnyIOBackend.connect_tcp

    async def spy(self: Any, host: str, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover - nie powinno zajść
        connects.append(host)
        return await original(self, host, *args, **kwargs)

    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", spy)

    with pytest.raises(MpzpDocumentSecurityError, match="niepubliczny"):
        await fetch_mpzp_document("https://bip.example.test/uchwala.pdf")

    assert len(calls) >= 2 and connects == []  # licznik niedozwolonych połączeń = 0
    assert mpzp_fetch.MPZP_MAX_REDIRECTS  # moduł załadowany bez zmian publicznego kontraktu


# --- rebinding: OgcClient --------------------------------------------------------------------------------


def test_ogc_client_blocks_rebinding_without_retrying_and_without_connecting() -> None:
    calls: list[str] = []

    def resolver(host: str) -> list[str]:
        calls.append(host)
        return [PUBLIC] if len(calls) == 1 else ["127.0.0.1"]  # 1. kontrola URL, 2. połączenie

    client = OgcClient(
        source_id="pog_app",
        config=OgcClientConfig(allowed_hosts=frozenset({"ogc.example.gov.pl"}), retries=3, backoff_seconds=0),
        resolver=resolver,
        sleep=lambda _s: None,
    )
    with client, pytest.raises(OgcTransportError, match="niedozwolonego IP"):
        client.fetch_wfs("https://ogc.example.gov.pl/wfs", type_name="app:Feature", srs_name="EPSG:2180")

    assert len(calls) == 2  # bez ponowień mimo retries=3
    assert client._pinning.blocked == 1 and client._pinning.connected == 0  # noqa: SLF001


# --- prawdziwe połączenie TLS: przypięty IP, SNI, Host, certyfikat po nazwie ----------------------------


def _make_pki(directory: Path, hostname: str) -> tuple[Path, Path, Path]:
    ca_key, ca_crt = directory / "ca.key", directory / "ca.crt"
    key, csr, crt, ext = directory / "srv.key", directory / "srv.csr", directory / "srv.crt", directory / "ext.cnf"
    run = lambda *args: subprocess.run(args, check=True, capture_output=True)  # noqa: E731
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(ca_key), "-out", str(ca_crt),
        "-subj", "/CN=Test CA", "-days", "2",
        "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(csr), "-subj", f"/CN={hostname}")
    ext.write_text(f"subjectAltName=DNS:{hostname}\n")
    run("openssl", "x509", "-req", "-in", str(csr), "-CA", str(ca_crt), "-CAkey", str(ca_key), "-CAcreateserial",
        "-out", str(crt), "-days", "2", "-extfile", str(ext))
    return ca_crt, crt, key


@pytest.fixture()
def tls_server(tmp_path: Path) -> Iterator[dict[str, Any]]:
    if shutil.which("openssl") is None:
        pytest.skip("brak openssl")
    hostname = "plan.example.test"
    ca, crt, key = _make_pki(tmp_path, hostname)
    seen: dict[str, Any] = {"sni": [], "host": []}
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(crt), str(key))
    context.sni_callback = lambda _sock, name, _ctx: seen["sni"].append(name)  # type: ignore[assignment,return-value]
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(5)
    stop = threading.Event()

    def serve() -> None:
        listener.settimeout(0.2)
        while not stop.is_set():
            try:
                raw, _ = listener.accept()
            except (TimeoutError, OSError):
                continue
            try:
                with context.wrap_socket(raw, server_side=True) as tls:
                    data = tls.recv(4096).decode("latin-1")
                    seen["host"].extend(line for line in data.split("\r\n") if line.lower().startswith("host:"))
                    tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            except (ssl.SSLError, OSError):
                pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    yield {"port": listener.getsockname()[1], "ca": ca, "hostname": hostname, "seen": seen}
    stop.set()
    thread.join(timeout=2)
    listener.close()


def test_real_tls_connection_goes_to_pinned_ip_with_name_for_sni_host_and_certificate(tls_server: dict[str, Any]) -> None:
    port, hostname = tls_server["port"], tls_server["hostname"]
    context = ssl.create_default_context(cafile=str(tls_server["ca"]))
    # Test dopuszcza loopback (serwer testowy), ale resolver sam wskazuje adres: nazwa nie istnieje w prawdziwym DNS.
    backend = PinnedSyncBackend(lambda _h, _p: ["127.0.0.1"], allow=lambda _a: True)

    with httpx.Client(transport=pinned_transport(backend, verify=context)) as client:
        response = client.get(f"https://{hostname}:{port}/dokument")

    assert response.status_code == 200 and response.text == "ok"
    assert tls_server["seen"]["sni"] == [hostname]  # SNI = nazwa, nie IP
    assert tls_server["seen"]["host"] == [f"Host: {hostname}:{port}"]  # nagłówek Host zachowany
    assert backend.stats.connected == 1


def test_real_tls_certificate_is_still_verified_against_the_name_not_the_pinned_ip(tls_server: dict[str, Any]) -> None:
    port = tls_server["port"]
    context = ssl.create_default_context(cafile=str(tls_server["ca"]))
    backend = PinnedSyncBackend(lambda _h, _p: ["127.0.0.1"], allow=lambda _a: True)

    with httpx.Client(transport=pinned_transport(backend, verify=context)) as client:
        with pytest.raises(httpx.ConnectError):  # certyfikat wystawiony dla innej nazwy
            client.get(f"https://inna-nazwa.example.test:{port}/dokument")


def test_default_policy_refuses_the_loopback_test_server_even_with_valid_certificate(tls_server: dict[str, Any]) -> None:
    port, hostname = tls_server["port"], tls_server["hostname"]
    context = ssl.create_default_context(cafile=str(tls_server["ca"]))
    backend = PinnedSyncBackend(lambda _h, _p: ["127.0.0.1"])  # domyślna polityka is_global

    with httpx.Client(transport=pinned_transport(backend, verify=context)) as client:
        with pytest.raises(httpx.ConnectError) as caught:
            client.get(f"https://{hostname}:{port}/dokument")

    assert isinstance(caught.value.__cause__, BlockedAddressError)
    assert tls_server["seen"]["sni"] == [] and backend.stats.connected == 0
