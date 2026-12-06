from datetime import datetime

from pydantic import BaseModel, Field


class PurchaseCreate(BaseModel):
    user_id: int = Field(gt=0)
    product_name: str = Field(min_length=1, max_length=100)
    purchased_cups: int = Field(gt=0)
    expires_at: datetime


class VoucherItem(BaseModel):
    voucher_id: int
    purchase_id: int
    merchant_id: int
    user_id: int
    product_name: str
    purchased_cups: int
    remaining_cups: int
    expires_at: datetime
    status: str


class VoucherListResponse(BaseModel):
    items: list[VoucherItem]


class RedemptionResponse(BaseModel):
    redemption_id: int
    voucher_id: int
    merchant_id: int
    user_id: int
    redeemed_cups: int
    remaining_cups: int
    status: str
    redeemed_at: datetime
