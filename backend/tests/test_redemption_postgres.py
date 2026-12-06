import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException, Response
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.api import redeem_voucher
from app.db.base import Base
from app.models import Merchant, Purchase, Redemption, User, Voucher


TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

if not TEST_DATABASE_URL:
    pytest.skip(
        "TEST_DATABASE_URL is required for PostgreSQL integration tests",
        allow_module_level=True,
    )

pg_engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
PgSessionLocal = sessionmaker(
    bind=pg_engine,
    autoflush=False,
    expire_on_commit=False,
)


@pytest.fixture(scope="module", autouse=True)
def postgres_schema():
    try:
        with pg_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError as exc:
        pytest.skip(f"PostgreSQL is unavailable: {exc}")

    Base.metadata.drop_all(pg_engine)
    Base.metadata.create_all(pg_engine)
    yield
    Base.metadata.drop_all(pg_engine)


def seed_voucher(purchased_cups: int) -> tuple[int, int, int]:
    with PgSessionLocal.begin() as db:
        merchant = Merchant(name="Postgres Test Coffee")
        user = User(
            display_name="Postgres Test User",
            email=f"postgres-{os.urandom(8).hex()}@example.com",
        )
        db.add_all([merchant, user])
        db.flush()

        purchase = Purchase(
            merchant_id=merchant.id,
            user_id=user.id,
            product_name="美式咖啡",
            purchased_cups=purchased_cups,
            purchased_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
        db.add(purchase)
        db.flush()

        voucher = Voucher(
            purchase_id=purchase.id,
            merchant_id=merchant.id,
            user_id=user.id,
            status="active",
        )
        db.add(voucher)
        db.flush()
        return merchant.id, user.id, voucher.id


def redeem_in_separate_session(merchant_id: int, voucher_id: int, key: str):
    db = PgSessionLocal()
    try:
        response = redeem_voucher(
            response=Response(),
            merchant_id=merchant_id,
            voucher_id=voucher_id,
            idempotency_key=key,
            db=db,
        )
        return ("success", response)
    except HTTPException as exc:
        return ("error", exc.status_code, exc.detail)
    finally:
        db.close()


def seed_voucher_for_owner(
    merchant_id: int,
    user_id: int,
    purchased_cups: int,
) -> int:
    with PgSessionLocal.begin() as db:
        purchase = Purchase(
            merchant_id=merchant_id,
            user_id=user_id,
            product_name="美式咖啡",
            purchased_cups=purchased_cups,
            purchased_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
        db.add(purchase)
        db.flush()
        voucher = Voucher(
            purchase_id=purchase.id,
            merchant_id=merchant_id,
            user_id=user_id,
            status="active",
        )
        db.add(voucher)
        db.flush()
        return voucher.id


def test_postgres_concurrent_last_cup_cannot_overredeem(postgres_schema):
    merchant_id, _, voucher_id = seed_voucher(purchased_cups=1)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda key: redeem_in_separate_session(
                    merchant_id,
                    voucher_id,
                    key,
                ),
                ["pg-last-cup-a", "pg-last-cup-b"],
            )
        )

    successes = [result for result in results if result[0] == "success"]
    errors = [result for result in results if result[0] == "error"]
    assert len(successes) == 1
    assert len(errors) == 1
    assert errors[0][1] == 409

    with PgSessionLocal() as db:
        assert (
            db.scalar(
                select(func.count(Redemption.id)).where(
                    Redemption.voucher_id == voucher_id
                )
            )
            == 1
        )
        assert db.scalar(select(Voucher.status).where(Voucher.id == voucher_id)) == "exhausted"


def test_postgres_concurrent_same_key_uses_unique_constraint_without_500(postgres_schema):
    merchant_id, user_id, first_voucher_id = seed_voucher(purchased_cups=10)
    second_voucher_id = seed_voucher_for_owner(merchant_id, user_id, purchased_cups=10)

    with PgSessionLocal() as db:
        first = db.get(Voucher, first_voucher_id)
        second = db.get(Voucher, second_voucher_id)
        assert first is not None
        assert second is not None
        assert first.merchant_id == merchant_id
        assert second.merchant_id == merchant_id
        assert first.user_id == user_id

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda voucher_id: redeem_in_separate_session(
                    merchant_id,
                    voucher_id,
                    "pg-same-key",
                ),
                [first_voucher_id, second_voucher_id],
            )
        )

    successes = [result for result in results if result[0] == "success"]
    errors = [result for result in results if result[0] == "error"]
    assert len(successes) == 1
    assert len(errors) == 1
    assert errors[0][1] == 409

    with PgSessionLocal() as db:
        redemption_count = sum(
            db.scalar(
                select(func.count(Redemption.id)).where(
                    Redemption.voucher_id == current_voucher_id
                )
            )
            for current_voucher_id in [first_voucher_id, second_voucher_id]
        )
        assert redemption_count == 1


def test_postgres_ten_parallel_redemptions_never_go_below_zero(postgres_schema):
    merchant_id, _, voucher_id = seed_voucher(purchased_cups=10)

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(
            executor.map(
                lambda index: redeem_in_separate_session(
                    merchant_id,
                    voucher_id,
                    f"pg-ten-cups-{index}",
                ),
                range(10),
            )
        )

    assert all(result[0] == "success" for result in results)
    with PgSessionLocal() as db:
        assert (
            db.scalar(
                select(func.count(Redemption.id)).where(
                    Redemption.voucher_id == voucher_id
                )
            )
            == 10
        )
        assert db.scalar(select(Voucher.status).where(Voucher.id == voucher_id)) == "exhausted"

        purchase_id = db.scalar(
            select(Voucher.purchase_id).where(Voucher.id == voucher_id)
        )
        purchased_cups = db.scalar(
            select(Purchase.purchased_cups).where(Purchase.id == purchase_id)
        )
        redeemed_cups = db.scalar(
            select(func.sum(Redemption.redeemed_cups)).where(
                Redemption.voucher_id == voucher_id
            )
        )
        assert purchased_cups - int(redeemed_cups or 0) == 0


def test_postgres_concurrent_same_voucher_same_key_is_idempotent(postgres_schema):
    merchant_id, _, voucher_id = seed_voucher(purchased_cups=10)

    def redeem_with_status():
        db = PgSessionLocal()
        response = Response(status_code=201)
        try:
            result = redeem_voucher(
                response=response,
                merchant_id=merchant_id,
                voucher_id=voucher_id,
                idempotency_key="pg-same-voucher-same-key",
                db=db,
            )
            return response.status_code, result
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: redeem_with_status(), range(2)))

    assert sorted(status_code for status_code, _ in results) == [200, 201]
    assert all(result.remaining_cups == 9 for _, result in results)

    with PgSessionLocal() as db:
        assert (
            db.scalar(
                select(func.count(Redemption.id)).where(
                    Redemption.voucher_id == voucher_id
                )
            )
            == 1
        )
        purchased_cups = db.scalar(
            select(Purchase.purchased_cups).where(
                Purchase.id
                == select(Voucher.purchase_id)
                .where(Voucher.id == voucher_id)
                .scalar_subquery()
            )
        )
        redeemed_cups = db.scalar(
            select(func.sum(Redemption.redeemed_cups)).where(
                Redemption.voucher_id == voucher_id
            )
        )
        assert purchased_cups - int(redeemed_cups or 0) == 9
