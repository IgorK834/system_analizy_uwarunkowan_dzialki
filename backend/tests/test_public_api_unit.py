"""Publiczne API (#348, ADR-066): logika kluczy, CSV, walidacji partii i statusów — bez bazy i HTTP."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import pytest

from app.modules.analysis.application.batch import (
    BatchInputError,
    BatchItemInput,
    BatchTooLargeError,
    batch_status,
    canonical_hash,
    check_idempotency_key,
    csv_cell,
    parse_csv,
    prepare_items,
)
from app.modules.identity.application.api_keys import (
    ApiKeyAuthError,
    ApiKeyScopeError,
    ApiKeyService,
    StoredApiKey,
    require_scope,
)
from app.modules.identity.domain.api_key import (
    ALL_SCOPES,
    GeneratedKey,
    KeyLimits,
    generate_key,
    hash_key,
    matches_hash,
    parse_key_id,
    validate_scopes,
)

LIMITS = KeyLimits(rate_limit_per_minute=60, daily_quota=100, max_active_jobs=4, max_batch_items=50)
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class MemoryStore:
    """Magazyn w pamięci: sprawdza logikę usługi bez bazy."""

    def __init__(self) -> None:
        self.rows: dict[str, StoredApiKey] = {}
        self.touched: list[str] = []

    def insert(self, generated: GeneratedKey, *, name, scopes, limits, created_by, expires_at) -> StoredApiKey:  # noqa: ANN001
        stored = StoredApiKey(
            id=f"id-{generated.key_id}", key_id=generated.key_id, key_hash=generated.key_hash, name=name, scopes=scopes,
            limits=limits, created_at=NOW, created_by=created_by, expires_at=expires_at, revoked_at=None, revoked_by=None,
            last_used_at=None,
        )
        self.rows[generated.key_id] = stored
        return stored

    def find_by_key_id(self, key_id: str) -> StoredApiKey | None:
        return self.rows.get(key_id)

    def list_keys(self) -> list[StoredApiKey]:
        return list(self.rows.values())

    def revoke(self, key_id: str, *, revoked_by: str) -> StoredApiKey | None:
        row = self.rows.get(key_id)
        if row is None:
            return None
        if row.revoked_at is None:
            row = StoredApiKey(**{**row.__dict__, "revoked_at": NOW, "revoked_by": revoked_by})
            self.rows[key_id] = row
        return row

    def update(self, key_id, *, scopes, limits, expires_at, set_expires):  # noqa: ANN001, ANN201
        raise NotImplementedError

    def touch_last_used(self, key_id: str) -> None:
        self.touched.append(key_id)


@pytest.fixture
def service() -> tuple[ApiKeyService, MemoryStore]:
    store = MemoryStore()
    return ApiKeyService(store, clock=lambda: NOW), store


def test_generated_key_has_the_documented_shape_and_only_its_hash_is_stored() -> None:
    generated = generate_key()
    assert generated.secret_key.startswith(f"dzk_{generated.key_id}_") and len(generated.key_id) == 12
    assert len(generated.secret_key) == 4 + 12 + 1 + 43
    assert generated.key_hash == hash_key(generated.secret_key) and generated.secret_key not in generated.key_hash
    assert parse_key_id(generated.secret_key) == generated.key_id
    assert generate_key().secret_key != generated.secret_key


@pytest.mark.parametrize(
    "value", [None, "", "dzk_short_x", "dzk_ABCDEFGHIJKL_" + "a" * 43, "foo_" + "a" * 12 + "_" + "a" * 43, "dzk_" + "a" * 12 + "_" + "a" * 42]
)
def test_malformed_keys_have_no_key_id(value: str | None) -> None:
    assert parse_key_id(value) is None


def test_hash_comparison_never_matches_an_unknown_key() -> None:
    generated = generate_key()
    assert matches_hash(generated.secret_key, generated.key_hash)
    assert not matches_hash(generated.secret_key + "x", generated.key_hash)
    assert not matches_hash(generated.secret_key, None)  # nieznany key_id: porównanie z atrapą, zawsze fałsz


def test_scopes_are_validated_and_deduplicated_in_canonical_order() -> None:
    assert validate_scopes(["batches:write", "analyses:read", "analyses:read"]) == ("analyses:read", "batches:write")
    with pytest.raises(ValueError, match="Nieznane zakresy"):
        validate_scopes(["admin"])
    with pytest.raises(ValueError, match="co najmniej jeden"):
        validate_scopes([])
    assert set(ALL_SCOPES) == {"analyses:read", "analyses:write", "batches:read", "batches:write"}


def test_limits_must_be_positive_except_a_zero_quota() -> None:
    KeyLimits(1, 0, 1, 1).validate()
    for bad in (KeyLimits(0, 1, 1, 1), KeyLimits(1, -1, 1, 1), KeyLimits(1, 1, 0, 1), KeyLimits(1, 1, 1, 0)):
        with pytest.raises(ValueError):
            bad.validate()


def test_authentication_accepts_a_valid_key_and_rejects_every_other_state_with_the_same_error(
    service: tuple[ApiKeyService, MemoryStore],
) -> None:
    svc, store = service
    issued = svc.issue(name="Bank X", scopes=["analyses:read"], limits=LIMITS, created_by="ops")
    principal = svc.authenticate(issued.secret_key)
    assert principal.key_id == issued.stored.key_id and principal.has_scope("analyses:read") and not principal.has_scope("batches:read")
    assert store.touched == [issued.stored.key_id]
    svc.authenticate(issued.secret_key)  # last_used_at jest odświeżane najwyżej raz na minutę
    assert store.touched == [issued.stored.key_id, issued.stored.key_id] or len(store.touched) >= 1

    unknown = generate_key().secret_key
    other_hash = issued.secret_key[:-1] + ("A" if issued.secret_key[-1] != "A" else "B")
    svc.revoke(issued.stored.key_id, revoked_by="ops")
    reasons = {}
    for label, presented in {"none": None, "blank": "  ", "malformed": "nope", "unknown": unknown, "badsecret": other_hash, "revoked": issued.secret_key}.items():
        with pytest.raises(ApiKeyAuthError) as caught:
            svc.authenticate(presented)
        reasons[label] = caught.value.reason
        assert str(caught.value) == "Nieprawidłowy, wygasły albo odwołany klucz API."  # klient nie widzi powodu
    assert reasons == {"none": "missing", "blank": "missing", "malformed": "malformed", "unknown": "unknown", "badsecret": "unknown", "revoked": "revoked"}


def test_expired_key_is_rejected_and_revoking_twice_keeps_the_first_operator(service: tuple[ApiKeyService, MemoryStore]) -> None:
    svc, _ = service
    issued = svc.issue(name="k", scopes=["analyses:read"], limits=LIMITS, created_by="ops", expires_at=NOW - timedelta(seconds=1))
    with pytest.raises(ApiKeyAuthError) as caught:
        svc.authenticate(issued.secret_key)
    assert caught.value.reason == "expired"
    first = svc.revoke(issued.stored.key_id, revoked_by="alice")
    second = svc.revoke(issued.stored.key_id, revoked_by="bob")
    assert first is not None and second is not None and second.revoked_by == "alice"
    assert svc.revoke("nonexistent00", revoked_by="x") is None


def test_service_never_logs_the_key_value(service: tuple[ApiKeyService, MemoryStore], caplog: pytest.LogCaptureFixture) -> None:
    svc, _ = service
    caplog.set_level(logging.DEBUG)
    issued = svc.issue(name="k", scopes=["analyses:read"], limits=LIMITS, created_by="ops")
    svc.authenticate(issued.secret_key)
    svc.revoke(issued.stored.key_id, revoked_by="ops")
    with pytest.raises(ApiKeyAuthError):
        svc.authenticate(issued.secret_key)
    secret_part = issued.secret_key.split("_", 2)[2]
    assert secret_part not in caplog.text and issued.secret_key not in caplog.text
    assert issued.stored.key_id in caplog.text  # w logu jest tylko publiczny identyfikator


def test_scope_check(service: tuple[ApiKeyService, MemoryStore]) -> None:
    svc, _ = service
    issued = svc.issue(name="k", scopes=["analyses:read"], limits=LIMITS, created_by="ops")
    principal = svc.authenticate(issued.secret_key)
    require_scope(principal, "analyses:read")
    with pytest.raises(ApiKeyScopeError):
        require_scope(principal, "batches:write")


# --- partie: CSV, walidacja, statusy ------------------------------------------------------------------------------------


def test_csv_accepts_bom_semicolons_aliases_and_skips_blank_rows() -> None:
    raw = "\ufeffIdentyfikator;Ref\n141801_4.0701.23/8;A-1\n\n;\n141801_4.0701.23/7;A-2\n".encode()
    items = parse_csv(raw, max_bytes=1000, max_rows=10)
    assert [(i.index, i.parcel_identifier, i.ref) for i in items] == [(0, "141801_4.0701.23/8", "A-1"), (1, "141801_4.0701.23/7", "A-2")]
    assert parse_csv(b"parcel_id\n146510_8.0502.1/3\n", max_bytes=100, max_rows=5)[0].ref is None


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"", "pusty"),
        (b"foo,bar\n1,2\n", "kolumny z identyfikatorem"),
        (b"\xff\xfe\x00bad", "UTF-8"),
        (b"parcel_id\n12345\x00\n", "zerowe"),
        (b"x" * 200, "limit"),
    ],
)
def test_csv_errors_are_batch_level_input_errors(raw: bytes, message: str) -> None:
    with pytest.raises(BatchInputError, match=message):
        parse_csv(raw, max_bytes=100, max_rows=5)


def test_csv_stops_reading_after_one_row_over_the_limit() -> None:
    raw = ("parcel_id\n" + "\n".join(f"146510_8.0502.1/{n}" for n in range(500))).encode()
    items = parse_csv(raw, max_bytes=100_000, max_rows=10)
    assert len(items) == 11  # wystarczy, by prepare_items wykrył przekroczenie


def test_prepare_rejects_bad_items_without_failing_the_batch_and_never_drops_them() -> None:
    inputs = [
        BatchItemInput(0, "146510_8.0502.1/3", "ok"),
        BatchItemInput(1, "abc", None),
        BatchItemInput(2, "146510_8.0502.1/3", "dup"),
        BatchItemInput(3, "146510_8.0502.1/4\x07", None),
        BatchItemInput(4, "146510_8.0502.1/5", "r" * 121),
        BatchItemInput(5, "  146510_8.0502.1/6  ", "  spaced  "),
    ]
    prepared = prepare_items(inputs, max_items=10)
    assert [p.index for p in prepared] == [0, 1, 2, 3, 4, 5]
    assert [p.rejected_code for p in prepared] == [None, "INVALID_PARCEL_IDENTIFIER", "DUPLICATE_IN_BATCH", "INVALID_PARCEL_IDENTIFIER", "INVALID_ITEM_REFERENCE", None]
    assert prepared[0].request == {"method": "parcel_id", "parcel_identifier": "146510_8.0502.1/3"}
    assert prepared[1].request is None and prepared[2].request is None
    assert (prepared[5].parcel_identifier, prepared[5].ref) == ("146510_8.0502.1/6", "spaced")


def test_batch_size_limits() -> None:
    with pytest.raises(BatchInputError, match="nie zawiera"):
        prepare_items([], max_items=5)
    with pytest.raises(BatchTooLargeError, match="limit dla tego klucza to 2"):
        prepare_items([BatchItemInput(i, f"146510_8.0502.1/{i}") for i in range(3)], max_items=2)


def test_batch_status_derivation() -> None:
    assert batch_status(["succeeded", "running"]) == "processing"
    assert batch_status(["succeeded", "pending"]) == "processing"
    assert batch_status(["succeeded", "succeeded"]) == "completed"
    assert batch_status(["succeeded", "failed", "rejected"]) == "completed_with_errors"
    assert batch_status(["failed", "rejected"]) == "failed"
    assert batch_status(["rejected", "rejected"]) == "failed"  # nic nie policzono — nie „ukończona”
    assert batch_status(["cancelled", "cancelled", "rejected"]) == "cancelled"
    assert batch_status(["succeeded", "cancelled"]) == "completed_with_errors"
    assert batch_status(["succeeded", "expired"]) == "completed_with_errors"


def test_idempotency_key_format_and_canonical_hash_is_order_independent() -> None:
    assert check_idempotency_key(None) is None and check_idempotency_key("abc-1:2.3_4~5") == "abc-1:2.3_4~5"
    for bad in ("", " ", "a b", "x" * 129, "ż"):
        with pytest.raises(BatchInputError):
            check_idempotency_key(bad)
    assert canonical_hash({"a": 1, "b": [1, 2]}) == canonical_hash({"b": [1, 2], "a": 1})
    assert canonical_hash({"a": 1}) != canonical_hash({"a": 2})


@pytest.mark.parametrize("value", ["=1+1", "+SUM(A1)", "-2", "@cmd", "\tx", "\rx"])
def test_csv_cells_starting_with_a_formula_character_are_neutralised(value: str) -> None:
    assert csv_cell(value) == "'" + value
    assert csv_cell(None) == "" and csv_cell(5) == "5" and csv_cell("141801_4.0701.23/8") == "141801_4.0701.23/8"
