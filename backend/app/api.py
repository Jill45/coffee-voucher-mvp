from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Merchant, Purchase, Redemption, User, Voucher
from app.schemas import (
    PurchaseCreate,
    RedemptionResponse,
    VoucherItem,
    VoucherListResponse,
)

router = APIRouter()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_expired(expires_at: datetime, now: datetime) -> bool:
    return as_utc(expires_at) <= as_utc(now)


def validate_expiry(expires_at: datetime, purchased_at: datetime) -> datetime:
    normalized_expiry = as_utc(expires_at)
    if normalized_expiry < purchased_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="expires_at must not be earlier than purchased_at",
        )
    return normalized_expiry


def remaining_cups(db: Session, voucher_id: int, purchased_cups: int) -> int:
    redeemed_cups = db.scalar(
        select(func.coalesce(func.sum(Redemption.redeemed_cups), 0)).where(
            Redemption.voucher_id == voucher_id
        )
    )
    return purchased_cups - int(redeemed_cups or 0)


def display_status(voucher: Voucher, purchase: Purchase) -> str:
    if (
        voucher.status == "active"
        and purchase.expires_at is not None
        and is_expired(purchase.expires_at, utc_now())
    ):
        return "expired"
    return voucher.status


def to_voucher_item(
    db: Session,
    voucher: Voucher,
    purchase: Purchase,
    redeemed_cups: int | None = None,
) -> VoucherItem:
    if redeemed_cups is None:
        remaining = remaining_cups(db, voucher.id, purchase.purchased_cups)
    else:
        remaining = purchase.purchased_cups - int(redeemed_cups or 0)

    if purchase.expires_at is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Purchase is missing expires_at",
        )

    return VoucherItem(
        voucher_id=voucher.id,
        purchase_id=purchase.id,
        merchant_id=voucher.merchant_id,
        user_id=voucher.user_id,
        product_name=purchase.product_name,
        purchased_cups=purchase.purchased_cups,
        remaining_cups=remaining,
        expires_at=as_utc(purchase.expires_at),
        status=display_status(voucher, purchase),
    )


def to_redemption_response(
    db: Session,
    redemption: Redemption,
    voucher: Voucher,
    purchase: Purchase,
) -> RedemptionResponse:
    if redemption.redeemed_at is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Redemption is missing redeemed_at",
        )

    return RedemptionResponse(
        redemption_id=redemption.id,
        voucher_id=voucher.id,
        merchant_id=voucher.merchant_id,
        user_id=voucher.user_id,
        redeemed_cups=redemption.redeemed_cups,
        remaining_cups=remaining_cups(db, voucher.id, purchase.purchased_cups),
        status=display_status(voucher, purchase),
        redeemed_at=as_utc(redemption.redeemed_at),
    )


@router.post(
    "/merchants/{merchant_id}/purchases",
    response_model=VoucherItem,
    status_code=status.HTTP_201_CREATED,
)
def create_purchase(
    payload: PurchaseCreate,
    merchant_id: int = Path(gt=0),
    db: Session = Depends(get_db),
) -> VoucherItem:
    purchased_at = utc_now()
    expires_at = validate_expiry(payload.expires_at, purchased_at)

    with db.begin():
        merchant = db.get(Merchant, merchant_id)
        if merchant is None:
            raise HTTPException(status_code=404, detail="Merchant not found")

        user = db.get(User, payload.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")

        purchase = Purchase(
            merchant_id=merchant_id,
            user_id=payload.user_id,
            product_name=payload.product_name,
            purchased_cups=payload.purchased_cups,
            purchased_at=purchased_at,
            expires_at=expires_at,
        )
        db.add(purchase)
        db.flush()

        voucher = Voucher(
            purchase_id=purchase.id,
            user_id=payload.user_id,
            merchant_id=merchant_id,
            status="active",
        )
        db.add(voucher)
        db.flush()

    return to_voucher_item(db, voucher, purchase, redeemed_cups=0)


@router.post(
    "/merchants/{merchant_id}/vouchers/{voucher_id}/redemptions",
    response_model=RedemptionResponse,
    status_code=status.HTTP_201_CREATED,
)
def redeem_voucher(
    response: Response,
    merchant_id: int = Path(gt=0),
    voucher_id: int = Path(gt=0),
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=255),
    db: Session = Depends(get_db),
) -> RedemptionResponse:
    state_error: str | None = None
    result: RedemptionResponse | None = None

    with db.begin():
        voucher = db.scalar(
            select(Voucher)
            .where(
                Voucher.id == voucher_id,
                Voucher.merchant_id == merchant_id,
            )
            .with_for_update()
        )
        if voucher is None:
            raise HTTPException(status_code=404, detail="Voucher not found")

        purchase = db.get(Purchase, voucher.purchase_id)
        if purchase is None or purchase.expires_at is None:
            raise HTTPException(status_code=500, detail="Voucher purchase is invalid")

        existing = db.scalar(
            select(Redemption).where(
                Redemption.merchant_id == merchant_id,
                Redemption.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            if existing.voucher_id != voucher_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency key was used for another voucher",
                )
            response.status_code = status.HTTP_200_OK
            result = to_redemption_response(db, existing, voucher, purchase)
        elif voucher.status == "expired":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Voucher is expired",
            )
        elif voucher.status == "exhausted":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Voucher is exhausted",
            )
        elif is_expired(purchase.expires_at, utc_now()):
            voucher.status = "expired"
            db.flush()
            state_error = "Voucher is expired"
        else:
            current_remaining = remaining_cups(
                db,
                voucher.id,
                purchase.purchased_cups,
            )
            if current_remaining <= 0:
                voucher.status = "exhausted"
                db.flush()
                state_error = "Voucher is exhausted"
            else:
                redemption = Redemption(
                    voucher_id=voucher.id,
                    merchant_id=voucher.merchant_id,
                    user_id=voucher.user_id,
                    idempotency_key=idempotency_key,
                    redeemed_cups=1,
                )

                try:
                    with db.begin_nested():
                        db.add(redemption)
                        db.flush()
                except IntegrityError:
                    existing = db.scalar(
                        select(Redemption).where(
                            Redemption.merchant_id == merchant_id,
                            Redemption.idempotency_key == idempotency_key,
                        )
                    )
                    if existing is None:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Idempotency key conflict",
                        )
                    if existing.voucher_id != voucher_id:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Idempotency key was used for another voucher",
                        )
                    response.status_code = status.HTTP_200_OK
                    result = to_redemption_response(
                        db,
                        existing,
                        voucher,
                        purchase,
                    )
                else:
                    if current_remaining - redemption.redeemed_cups == 0:
                        voucher.status = "exhausted"
                    db.flush()
                    result = to_redemption_response(
                        db,
                        redemption,
                        voucher,
                        purchase,
                    )

    if state_error is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=state_error,
        )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Redemption did not produce a response",
        )
    return result


@router.get("/users/{user_id}/vouchers", response_model=VoucherListResponse)
def list_user_vouchers(
    user_id: int = Path(gt=0),
    db: Session = Depends(get_db),
) -> VoucherListResponse:
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")

    redeemed_cups = (
        select(func.coalesce(func.sum(Redemption.redeemed_cups), 0))
        .where(Redemption.voucher_id == Voucher.id)
        .scalar_subquery()
    )
    statement = (
        select(Voucher, Purchase, redeemed_cups.label("redeemed_cups"))
        .join(Purchase, Voucher.purchase_id == Purchase.id)
        .where(Voucher.user_id == user_id)
        .order_by(Voucher.created_at.desc(), Voucher.id.desc())
    )

    items = [
        to_voucher_item(db, voucher, purchase, redeemed)
        for voucher, purchase, redeemed in db.execute(statement).all()
    ]
    return VoucherListResponse(items=items)
