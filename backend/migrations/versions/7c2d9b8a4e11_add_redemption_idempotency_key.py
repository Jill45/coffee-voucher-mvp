"""add redemption idempotency key

Revision ID: 7c2d9b8a4e11
Revises: 35bb885f32de
Create Date: 2026-11-03 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7c2d9b8a4e11"
down_revision: Union[str, Sequence[str], None] = "35bb885f32de"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "redemptions",
        sa.Column("idempotency_key", sa.String(length=255), nullable=True),
    )
    op.execute(
        sa.text(
            "UPDATE redemptions "
            "SET idempotency_key = 'legacy-' || id "
            "WHERE idempotency_key IS NULL"
        )
    )
    op.alter_column("redemptions", "idempotency_key", nullable=False)
    op.create_unique_constraint(
        "uq_redemptions_merchant_idempotency_key",
        "redemptions",
        ["merchant_id", "idempotency_key"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_redemptions_merchant_idempotency_key",
        "redemptions",
        type_="unique",
    )
    op.drop_column("redemptions", "idempotency_key")
