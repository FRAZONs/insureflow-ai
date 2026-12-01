import uuid

import pytest

from app.services.idempotency import parse_key, request_hash
from insureflow_common.errors import ValidationFailed


def test_parse_key_accepts_uuid():
    """FR-BIL-05."""
    key = uuid.uuid4()
    assert parse_key(f" {key} ") == key


@pytest.mark.parametrize(
    ("raw", "code"),
    [(None, "IDEMPOTENCY_KEY_REQUIRED"), ("", "IDEMPOTENCY_KEY_REQUIRED"), ("abc", "INVALID_IDEMPOTENCY_KEY")],
)
def test_parse_key_rejects_missing_or_invalid(raw, code):
    """FR-BIL-05: missing or non-UUID key is 400."""
    with pytest.raises(ValidationFailed) as exc:
        parse_key(raw)
    assert exc.value.code == code and exc.value.status == 400


def test_request_hash_is_canonical_and_scoped():
    a = request_hash("s", {"b": 1, "a": uuid.UUID(int=1)})
    assert a == request_hash("s", {"a": uuid.UUID(int=1), "b": 1})
    assert a != request_hash("other", {"a": uuid.UUID(int=1), "b": 1})
    assert a != request_hash("s", {"a": uuid.UUID(int=1), "b": 2})
