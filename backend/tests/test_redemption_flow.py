from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.api import is_expired
from app.main import app
from app.models import Merchant, Purchase, Redemption, User, Voucher


test_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    expire_on_commit=False,
)


@pytest.fixture
def client():
    Base.metadata.create_all(test_engine)
    db = TestingSessionLocal()

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app), db
    finally:
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(test_engine)


@pytest.fixture
def seeded_ids(client):
    _, db = client
    merchant = Merchant(name="Test Coffee")
    other_merchant = Merchant(name="Other Coffee")
    user = User(display_name="Test User", email="test-redemption@example.com")
    db.add_all([merchant, other_merchant, user])
    db.commit()
    return merchant.id, other_merchant.id, user.id


def create_voucher(test_client, merchant_id, user_id, purchased_cups=10):
    response = test_client.post(
        f"/merchants/{merchant_id}/purchases",
        json={
            "user_id": user_id,
            "product_name": "美式咖啡",
            "purchased_cups": purchased_cups,
            "expires_at": "2099-12-31T23:59:59Z",
        },
    )
    assert response.status_code == 201
    return response.json()


@pytest.mark.parametrize(
    ("now_offset", "expected"),
    [
        (timedelta(seconds=-1), False),
        (timedelta(0), True),
        (timedelta(seconds=1), True),
    ],
)
def test_expiry_boundary_is_exclusive(now_offset, expected):
    expires_at = datetime(2027, 1, 1, 16, 0, tzinfo=timezone.utc)

    assert is_expired(expires_at, expires_at + now_offset) is expected


def seed_voucher(
    db,
    merchant_id,
    user_id,
    purchased_cups=10,
    expires_at=None,
    voucher_status="active",
):
    purchased_at = datetime.now(timezone.utc) - timedelta(days=1)
    purchase = Purchase(
        merchant_id=merchant_id,
        user_id=user_id,
        product_name="美式咖啡",
        purchased_cups=purchased_cups,
        purchased_at=purchased_at,
        expires_at=expires_at or datetime(2099, 12, 31, tzinfo=timezone.utc),
    )
    db.add(purchase)
    db.flush()
    voucher = Voucher(
        purchase_id=purchase.id,
        merchant_id=merchant_id,
        user_id=user_id,
        status=voucher_status,
    )
    db.add(voucher)
    db.commit()
    return voucher.id


def test_redeem_one_cup_and_query_remaining_nine(client, seeded_ids):
    test_client, db = client
    merchant_id, _, user_id = seeded_ids
    created = create_voucher(test_client, merchant_id, user_id)

    response = test_client.post(
        f"/merchants/{merchant_id}/vouchers/{created['voucher_id']}/redemptions",
        headers={"Idempotency-Key": "redeem-1"},
        json={},
    )

    assert response.status_code == 201
    result = response.json()
    assert result["redeemed_cups"] == 1
    assert result["remaining_cups"] == 9
    assert result["status"] == "active"
    assert db.scalar(select(Redemption.id)) is not None

    list_response = test_client.get(f"/users/{user_id}/vouchers")

    assert list_response.status_code == 200
    assert list_response.json()["items"][0]["remaining_cups"] == 9


def test_same_idempotency_key_does_not_create_second_redemption(client, seeded_ids):
    test_client, db = client
    merchant_id, _, user_id = seeded_ids
    created = create_voucher(test_client, merchant_id, user_id)
    path = f"/merchants/{merchant_id}/vouchers/{created['voucher_id']}/redemptions"

    first_response = test_client.post(
        path,
        headers={"Idempotency-Key": "same-key"},
        json={},
    )
    retry_response = test_client.post(
        path,
        headers={"Idempotency-Key": "same-key"},
        json={},
    )

    assert first_response.status_code == 201
    assert retry_response.status_code == 200
    assert retry_response.json()["remaining_cups"] == 9
    assert db.scalar(select(func.count(Redemption.id))) == 1


def test_same_idempotency_key_cannot_be_used_for_another_voucher(client, seeded_ids):
    test_client, db = client
    merchant_id, _, user_id = seeded_ids
    first = create_voucher(test_client, merchant_id, user_id)
    second = create_voucher(test_client, merchant_id, user_id)

    first_response = test_client.post(
        f"/merchants/{merchant_id}/vouchers/{first['voucher_id']}/redemptions",
        headers={"Idempotency-Key": "conflicting-key"},
        json={},
    )
    conflict_response = test_client.post(
        f"/merchants/{merchant_id}/vouchers/{second['voucher_id']}/redemptions",
        headers={"Idempotency-Key": "conflicting-key"},
        json={},
    )

    assert first_response.status_code == 201
    assert conflict_response.status_code == 409
    assert db.scalar(select(func.count(Redemption.id))) == 1


def test_expired_voucher_is_persisted_and_not_redeemed(client, seeded_ids):
    test_client, db = client
    merchant_id, _, user_id = seeded_ids
    voucher_id = seed_voucher(
        db,
        merchant_id,
        user_id,
        expires_at=datetime(2000, 1, 1, tzinfo=timezone.utc),
    )

    response = test_client.post(
        f"/merchants/{merchant_id}/vouchers/{voucher_id}/redemptions",
        headers={"Idempotency-Key": "expired-key"},
        json={},
    )

    assert response.status_code == 409
    assert db.get(Voucher, voucher_id).status == "expired"
    assert db.scalar(select(Redemption.id)) is None


def test_exhausted_voucher_is_not_redeemed(client, seeded_ids):
    test_client, db = client
    merchant_id, _, user_id = seeded_ids
    voucher_id = seed_voucher(
        db,
        merchant_id,
        user_id,
        purchased_cups=1,
        voucher_status="exhausted",
    )

    response = test_client.post(
        f"/merchants/{merchant_id}/vouchers/{voucher_id}/redemptions",
        headers={"Idempotency-Key": "exhausted-key"},
        json={},
    )

    assert response.status_code == 409
    assert db.scalar(select(Redemption.id)) is None


def test_last_cup_marks_voucher_exhausted(client, seeded_ids):
    test_client, db = client
    merchant_id, _, user_id = seeded_ids
    created = create_voucher(test_client, merchant_id, user_id, purchased_cups=1)

    response = test_client.post(
        f"/merchants/{merchant_id}/vouchers/{created['voucher_id']}/redemptions",
        headers={"Idempotency-Key": "last-cup-key"},
        json={},
    )

    assert response.status_code == 201
    assert response.json()["remaining_cups"] == 0
    assert response.json()["status"] == "exhausted"
    assert db.get(Voucher, created["voucher_id"]).status == "exhausted"


def test_wrong_merchant_and_invalid_voucher_are_rejected(client, seeded_ids):
    test_client, db = client
    merchant_id, other_merchant_id, user_id = seeded_ids
    created = create_voucher(test_client, merchant_id, user_id)

    wrong_merchant = test_client.post(
        f"/merchants/{other_merchant_id}/vouchers/{created['voucher_id']}/redemptions",
        headers={"Idempotency-Key": "wrong-merchant-key"},
        json={},
    )
    invalid_voucher = test_client.post(
        f"/merchants/{merchant_id}/vouchers/999/redemptions",
        headers={"Idempotency-Key": "invalid-voucher-key"},
        json={},
    )

    assert wrong_merchant.status_code == 404
    assert invalid_voucher.status_code == 404
    assert db.scalar(select(Redemption.id)) is None


def test_redemption_flush_failure_rolls_back_redemption_and_status(
    client, seeded_ids, monkeypatch
):
    test_client, db = client
    merchant_id, _, user_id = seeded_ids
    created = create_voucher(test_client, merchant_id, user_id)
    original_flush = Session.flush
    flush_count = 0

    def fail_after_redemption_insert(session, *args, **kwargs):
        nonlocal flush_count
        flush_count += 1
        if flush_count == 2:
            raise SQLAlchemyError("forced redemption flush failure")
        return original_flush(session, *args, **kwargs)

    monkeypatch.setattr(Session, "flush", fail_after_redemption_insert)

    with pytest.raises(SQLAlchemyError, match="forced redemption flush failure"):
        test_client.post(
            f"/merchants/{merchant_id}/vouchers/{created['voucher_id']}/redemptions",
            headers={"Idempotency-Key": "rollback-key"},
            json={},
        )

    assert flush_count == 2
    assert db.scalar(select(Redemption.id)) is None
    assert db.get(Voucher, created["voucher_id"]).status == "active"
