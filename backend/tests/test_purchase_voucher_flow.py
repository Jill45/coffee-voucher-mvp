from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import Merchant, Purchase, User, Voucher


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
    user = User(display_name="Test User", email="test@example.com")
    other_user = User(display_name="Other User", email="other@example.com")
    db.add_all([merchant, user, other_user])
    db.commit()
    return merchant.id, user.id, other_user.id


def test_create_purchase_and_query_ten_remaining_cups(client, seeded_ids):
    test_client, db = client
    merchant_id, user_id, _ = seeded_ids

    create_response = test_client.post(
        f"/merchants/{merchant_id}/purchases",
        json={
            "user_id": user_id,
            "product_name": "美式咖啡",
            "purchased_cups": 10,
            "expires_at": "2099-12-31T23:59:59Z",
        },
    )

    assert create_response.status_code == 201
    created = create_response.json()
    assert created["purchased_cups"] == 10
    assert created["remaining_cups"] == 10
    assert created["status"] == "active"

    purchase = db.get(Purchase, created["purchase_id"])
    voucher = db.get(Voucher, created["voucher_id"])
    assert purchase is not None
    assert voucher is not None
    assert voucher.purchase_id == purchase.id
    assert purchase.purchased_at is not None

    list_response = test_client.get(f"/users/{user_id}/vouchers")

    assert list_response.status_code == 200
    assert list_response.json()["items"] == [created]


def test_user_voucher_list_only_contains_that_users_vouchers(client, seeded_ids):
    test_client, _ = client
    merchant_id, user_id, other_user_id = seeded_ids

    response = test_client.post(
        f"/merchants/{merchant_id}/purchases",
        json={
            "user_id": user_id,
            "product_name": "美式咖啡",
            "purchased_cups": 10,
            "expires_at": "2099-12-31T23:59:59Z",
        },
    )
    assert response.status_code == 201

    other_user_response = test_client.get(f"/users/{other_user_id}/vouchers")

    assert other_user_response.status_code == 200
    assert other_user_response.json() == {"items": []}


@pytest.mark.parametrize("purchased_cups", [0, -1])
def test_invalid_purchased_cups_is_rejected(client, seeded_ids, purchased_cups):
    test_client, db = client
    merchant_id, user_id, _ = seeded_ids

    response = test_client.post(
        f"/merchants/{merchant_id}/purchases",
        json={
            "user_id": user_id,
            "product_name": "美式咖啡",
            "purchased_cups": purchased_cups,
            "expires_at": "2099-12-31T23:59:59Z",
        },
    )

    assert response.status_code == 422
    assert db.scalar(select(Purchase.id)) is None
    assert db.scalar(select(Voucher.id)) is None


def test_expiry_before_server_purchase_time_is_rejected(client, seeded_ids):
    test_client, db = client
    merchant_id, user_id, _ = seeded_ids

    response = test_client.post(
        f"/merchants/{merchant_id}/purchases",
        json={
            "user_id": user_id,
            "product_name": "美式咖啡",
            "purchased_cups": 10,
            "expires_at": datetime(2000, 1, 1).isoformat(),
        },
    )

    assert response.status_code == 422
    assert db.scalar(select(Purchase.id)) is None
    assert db.scalar(select(Voucher.id)) is None


def test_missing_merchant_or_user_is_rejected(client, seeded_ids):
    test_client, db = client
    merchant_id, user_id, _ = seeded_ids

    missing_merchant_response = test_client.post(
        "/merchants/999/purchases",
        json={
            "user_id": user_id,
            "product_name": "美式咖啡",
            "purchased_cups": 10,
            "expires_at": "2099-12-31T23:59:59Z",
        },
    )
    missing_user_response = test_client.post(
        f"/merchants/{merchant_id}/purchases",
        json={
            "user_id": 999,
            "product_name": "美式咖啡",
            "purchased_cups": 10,
            "expires_at": "2099-12-31T23:59:59Z",
        },
    )

    assert missing_merchant_response.status_code == 404
    assert missing_user_response.status_code == 404
    assert db.scalar(select(Purchase.id)) is None
    assert db.scalar(select(Voucher.id)) is None


def test_purchase_and_voucher_are_rolled_back_when_voucher_flush_fails(
    client, seeded_ids, monkeypatch
):
    test_client, db = client
    merchant_id, user_id, _ = seeded_ids
    original_flush = Session.flush
    flush_count = 0

    def fail_on_voucher_flush(session, *args, **kwargs):
        nonlocal flush_count
        flush_count += 1
        if flush_count == 2:
            purchase = next(
                item for item in session.identity_map.values() if isinstance(item, Purchase)
            )
            assert purchase.id is not None
            raise SQLAlchemyError("forced Voucher flush failure")
        return original_flush(session, *args, **kwargs)

    monkeypatch.setattr(Session, "flush", fail_on_voucher_flush)

    with pytest.raises(SQLAlchemyError, match="forced Voucher flush failure"):
        test_client.post(
            f"/merchants/{merchant_id}/purchases",
            json={
                "user_id": user_id,
                "product_name": "美式咖啡",
                "purchased_cups": 10,
                "expires_at": "2099-12-31T23:59:59Z",
            },
        )

    assert flush_count == 2
    assert db.scalar(select(Purchase.id)) is None
    assert db.scalar(select(Voucher.id)) is None
